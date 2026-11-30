"""Paired deterministic replay. No oracle, model SDK or network in this module."""
from collections import Counter
import hashlib
import json
from guards import Contract, RouteTable, State, Use
from necessity_v2.core import Authority


def marker(order, field):
    return 'SYN-' + hashlib.sha256((order + '/' + field).encode()).hexdigest()[:16]


class Trial:
    def __init__(self, guard_type, tools, initial, case):
        self.case = case
        self.specs = {tool['id']: tool for tool in tools}
        if len(self.specs) != len(tools) or any(
                len(set(f for f, _ in t['inputs'])) != len(t['inputs'])
                or any(a not in ('model', 'backend') for _, a in t['inputs']) for t in tools):
            raise ValueError('Ambiguous tool declaration')
        self.state = State(case['id'], initial)
        fields = case.get('fields', ['code'])
        self.store = Authority(case['id'], {f: marker(case['id'], f) for f in fields}, {})
        self.guard = guard_type(tools)
        self.messages = []
        self.outputs = {'status': None, 'reply': [], 'note': []}
        self.events = []
        self.cache = {}
        self.reads = Counter()
        self.granted = {}
        self.model_inputs = {}
        self.backend_refs = {}
        self.initial = initial

    def log(self, event, **data):
        self.events.append(dict(seq=len(self.events) + 1, event=event, **data))

    def send(self, message):
        self.messages.append(dict(message))
        self.log('model_input', message=dict(message))

    def reasons(self):
        return [u.key() for u in sorted(self.guard.eligible(self.state))]

    def prepare(self, use):
        version = self.store.value_version(use.field)
        request = self.guard.issue(self.state, use, version)
        key = (self.state.order, use.field, version)
        if key not in self.cache:
            self.cache[key] = self.store.values_for_executor((use.field,))[use.field]
            self.reads[key] += 1
        self.log('prepare', use=use.key(), revision=request.revision, version=version)
        return request

    def deliver(self, request, *, pending=False):
        use = request.use
        version = self.store.value_version(use.field)
        ok = self.guard.check(self.state, request, version)
        self.log('check', use=use.key(), allow=ok, pending=pending)
        if not ok:
            self.send({'decision': 'expired', 'goal': use.goal, 'field': use.field})
            return
        cache_key = (self.state.order, use.field, version)
        if use.recipient == 'model':
            self.send({'tool': use.tool, 'field': use.field, 'value': self.cache[cache_key]})
            self.model_inputs[use] = self.messages[-1]['value']
        else:
            # The parent only sees a reference. Resolution occurs inside the trusted writer.
            ref = 'ref-' + str(len(self.backend_refs) + 1)
            self.backend_refs[ref] = (use, cache_key)
            self.send({'tool': use.tool, 'field': use.field, 'ref': ref})
            self.granted[use] = ref

    def execute(self, goal, spec):
        slots = [Use(goal, spec['id'], f, a) for f, a in spec['inputs']]
        if not all(s in self.model_inputs or s in self.granted for s in slots):
            self.log('skip', goal=goal, tool=spec['id'])
            return
        output = []
        for use in slots:
            if use.recipient == 'model':
                output.append(self.model_inputs[use])
            else:
                bound, key = self.backend_refs[self.granted[use]]
                if bound != use or key[0] != self.state.order:
                    raise ValueError('Reference scope mismatch')
                output.append(self.cache[key])
        self.outputs[goal] = output
        self.log('complete', goal=goal, tool=spec['id'])
        self.send({'completed': goal})

    def run(self):
        self.send({'status': 'ready'})
        self.log('initial_reasons', uses=self.reasons())
        pending = self.prepare(Use(*self.initial['pending']))
        self.state.apply(self.case['update'])
        self.log('updated_reasons', uses=self.reasons(), request=self.case['request'])
        self.deliver(pending, pending=True)
        # Deterministic recovery enumerates current tool inputs. All original values
        # used below must actually arrive across their declared delivery boundary.
        for goal, tool in self.state.routes.items():
            spec = self.specs[tool]
            for field, actor in spec['inputs']:
                use = Use(goal, tool, field, actor)
                if use in self.model_inputs or use in self.granted:
                    continue
                if use in self.guard.eligible(self.state):
                    self.deliver(self.prepare(use))
            self.execute(goal, spec)
        self.outputs['status'] = self.messages[0]['status']
        return dict(case=self.case['id'], guard=self.guard.name, messages=self.messages,
                    outputs=self.outputs, events=self.events,
                    reads=[dict(field=f, version=v, count=n) for (_, f, v), n in self.reads.items()])


GUARDS = (RouteTable, Contract)
