import {spawn} from 'node:child_process';
import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';
import {root,cli} from './common.mjs';
const children=[];
for(const [name,args] of [
  ['observer',[fileURLToPath(new URL('observer.mjs',import.meta.url))]],
  ['relay',[fileURLToPath(new URL('relay.mjs',import.meta.url))]],
  ['gateway',[cli,'--profile','online-study','gateway','run']]]){
  const fd=fs.openSync(path.join(root,name+'.log'),'a',0o600);
  const child=spawn(process.execPath,['--disable-warning=ExperimentalWarning',...args],{stdio:['ignore',fd,fd]});
  fs.closeSync(fd);children.push(child);
}
let stopping=false;
function stop(code){if(stopping)return;stopping=true;for(const c of children)c.kill('SIGTERM');setTimeout(()=>process.exit(code),1500);}
for(const c of children)c.on('exit',(code)=>stop(code||0));
process.on('SIGTERM',()=>stop(0));process.on('SIGINT',()=>stop(0));
