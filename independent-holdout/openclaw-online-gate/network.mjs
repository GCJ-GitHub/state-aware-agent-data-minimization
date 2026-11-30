import http from 'node:http';
export function listen(port,handler){
  const server=http.createServer(async(req,res)=>{
    try{const chunks=[];for await(const b of req)chunks.push(b);await handler(req,res,Buffer.concat(chunks));}
    catch(e){if(!res.headersSent)res.writeHead(502);res.end('local study adapter failed');console.error('adapter',String(e.message).slice(0,140));}
  });server.listen(port,'127.0.0.1',()=>console.log('local ready',port));return server;
}
export function forward(req,res,port,body,onEnd){
  const headers={'content-type':req.headers['content-type']||'application/json','content-length':body.length};
  if(port===19736 && req.headers['x-study-request'])headers['x-study-request']=req.headers['x-study-request'];
  return new Promise((resolve,reject)=>{
    const out=http.request({hostname:'127.0.0.1',port,path:req.url,method:req.method,headers},up=>{
      res.writeHead(up.statusCode,up.headers);let tail='';
      up.on('data',b=>{tail=(tail+b.toString()).slice(-1200);});
      up.on('error',reject);up.on('end',()=>{onEnd?.(up.statusCode,/"done"\s*:\s*true/.test(tail));resolve();});
      up.pipe(res);
    });out.on('error',reject);out.end(body);
  });
}
