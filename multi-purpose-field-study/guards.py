"""Two local delivery guards. Authority, execution, inputs and recovery are shared."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from necessity_v2.core import Action, Registry


@dataclass(frozen=True, order=True)
class Use:
    goal: str
    tool: str
    field: str
    recipient: str

    def key(self):
        return [self.goal, self.tool, self.field, self.recipient]


@dataclass(frozen=True)
class Request:
    order: str
    use: Use
    revision: int
    stamp: tuple


class State:
    def __init__(self, order, initial):
        self.order = order
        self.routes = dict(initial['routes'])
        self.permissions = {actor: set(fs) for actor, fs in initial['permissions'].items()}
        self.revision = 0
        self.route_versions = Counter()
        self.permission_versions = Counter()
        self.snapshots = []
        self.record()

    def record(self):
        self.snapshots.append((dict(self.routes), {a: set(fs) for a, fs in self.permissions.items()}))

    def apply(self, update):
        routes = dict(update.get('routes', self.routes))
        permissions = {a: set(fs) for a, fs in update.get('permissions', self.permissions).items()}
        for goal in self.routes.keys() | routes.keys():
            if self.routes.get(goal) != routes.get(goal):
                self.route_versions[goal] += 1
        for actor in self.permissions.keys() | permissions.keys():
            for field in self.permissions.get(actor, set()) ^ permissions.get(actor, set()):
                self.permission_versions[actor, field] += 1
        self.routes, self.permissions = routes, permissions
        self.revision += 1
        self.record()

    def stamp(self, use, field_version):
        return (self.route_versions[use.goal], self.permission_versions[use.recipient, use.field], field_version)


def authorized(use, permissions):
    return use.field in permissions.get(use.recipient, ())


class RouteTable:
    name = 'route'

    def __init__(self, tools):
        self.rows = frozenset(Use(t['output'], t['id'], field, actor)
                              for t in tools for field, actor in t['inputs'])

    def eligible(self, state):
        active = {row for row in self.rows if state.routes.get(row.goal) == row.tool}
        blocked_goals = {row.goal for row in active if not authorized(row, state.permissions)}
        return {row for row in active if row.goal not in blocked_goals}

    def issue(self, state, use, field_version):
        if use not in self.eligible(state):
            raise ValueError('Ineligible request')
        return Request(state.order, use, state.revision, (field_version,))

    def check(self, state, request, field_version):
        use = request.use
        # A route restored later cannot silently resurrect a withdrawn grant.
        if request.order != state.order or use not in self.eligible(state):
            return False
        uninterrupted = all(routes.get(use.goal) == use.tool and authorized(use, perms)
                            for routes, perms in state.snapshots[request.revision:])
        return uninterrupted and request.stamp == (field_version,)


class Contract:
    name = 'contract'

    def __init__(self, tools):
        actions = [Action(t['id'], t['id'], t['output'], fields=tuple(map(tuple, t['inputs'])))
                   for t in tools]
        self.registry = Registry(actions)

    def eligible(self, state):
        reasons = set()
        for goal, selected in state.routes.items():
            for plan in self.registry.plans((goal,)):
                if selected not in plan.roots:
                    continue
                slots = {Use(goal, selected, field, actor) for field, actor in plan.fields}
                if all(authorized(use, state.permissions) for use in slots):
                    reasons.update(slots)
        return reasons

    def issue(self, state, use, field_version):
        if use not in self.eligible(state):
            raise ValueError('Ineligible request')
        return Request(state.order, use, state.revision, state.stamp(use, field_version))

    def check(self, state, request, field_version):
        return (state.order == request.order and request.use in self.eligible(state)
                and request.stamp == state.stamp(request.use, field_version))
