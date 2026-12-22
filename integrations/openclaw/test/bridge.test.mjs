import {test} from 'node:test';
import assert from 'node:assert/strict';
import plugin from '../index.mjs';
import {mkdtemp,writeFile,readFile,rm,access} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createServer} from 'node:http';
import {pathToFileURL} from 'node:url';

test('ordinary and forged factory bindings cannot obtain business tools', () => {
  let factory;
  plugin.register({pluginConfig: {}, registerTool(value) { factory=value; }, on() {}});
  assert.equal(factory.create({toolBindings:{}, assertInvocationCurrent(){}}), null);
  assert.equal(factory.create({toolBindings:{'mywellife.ingress':{senderId:'fictional'}}, assertInvocationCurrent(){}}), null);
  assert.equal(factory.create({toolBindings:{'mywellife.ingress':{handle:'0'.repeat(64)}}, assertInvocationCurrent(){}}), null);
});

async function fixture(t, run, implementation=plugin,{cloneBindings=false,backendValue='latest',waitForBackend}={}) {
  const dir=await mkdtemp(join(tmpdir(),'mywellife-adapter-test-'));
  await writeFile(join(dir,'binding.json'),JSON.stringify({sender_id:'fictional-owner',chat_id:'fictional-chat',account_id:'fictional-account'}),{mode:0o600});
  await writeFile(join(dir,'secret.json'),JSON.stringify({token:'fictional-test-credential-not-valid-0000'}),{mode:0o600});
  const calls=[];let handler,factory,retained,bindings,runContext;const delivered=[],logs=[];
  // Public host runContext contract: registrations share cloned JSON, no closures.
  const contexts=new Map();
  const closedRuns=new Set();
  const scratch={
    setRunContext({runId,namespace,value,unset}){if(closedRuns.has(runId))return false;const key=runId+'\0'+namespace;if(unset)contexts.delete(key);else {if(Buffer.byteLength(JSON.stringify(value))>262144)return false;contexts.set(key,structuredClone(value));}return true;},
    getRunContext({runId,namespace}){return structuredClone(contexts.get(runId+'\0'+namespace));},
    clearRunContext({runId,namespace}){if(namespace)contexts.delete(runId+'\0'+namespace);else for(const key of contexts.keys())if(key.startsWith(runId+'\0'))contexts.delete(key);},
  };
  const server=createServer(async(req,res)=>{
    const parts=[];for await(const part of req)parts.push(part);
    const bytes=Buffer.concat(parts);const body=req.url.endsWith('workbook')?null:JSON.parse(bytes.toString());
    calls.push({url:req.url,body,headers:req.headers,bytes});res.setHeader('Content-Type','application/json');
    if(waitForBackend)await waitForBackend;
    if(req.url.endsWith('artifact'))return res.end(Buffer.from('PK-fictional-workbook'));
    res.end(JSON.stringify(body?.action==='exports.generate'?{outcome:'saved',result:{artifact:{id:'fictional-generated-artifact'}}}:{outcome:'found',result:{value:backendValue}}));
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(async()=>{await new Promise(resolve=>server.close(resolve));await rm(dir,{recursive:true,force:true});});
  implementation.register({runContext:scratch,pluginConfig:{bindingFile:join(dir,'binding.json'),secretFile:join(dir,'secret.json'),bridgeUrl:`http://127.0.0.1:${server.address().port}/api/feishu/`,inboundMediaRoot:dir,workspaceDir:dir,agentId:'test-only'},
    registerTool(value){factory=value;},on(name,value){assert.equal(name,'reply_dispatch');handler=value;},
    logger:{info(value){logs.push(value);},warn(value){logs.push(value);}},
    runtime:{agent:{async runEmbeddedAgent(params){
      assert.deepEqual(params.toolsAllow,['mywellife_business']);assert.equal(params.disableMessageTool,true);
      bindings=params.toolBindings;
      runContext={agentId:params.agentId,sessionId:params.sessionId};
      retained=factory.create({...runContext,toolBindings:cloneBindings?structuredClone(params.toolBindings):params.toolBindings,assertInvocationCurrent(){}});
      return await run(retained,params) ?? {payloads:[{text:'fictional result'}]};
    }}}});
  const hook={cfg:{},turnAdoption:{async adopt(){},assertCurrent(){}},recordProcessed(){},markIdle(){},dispatcher:{supportsSettledReceipt:true,
    sendFinalReply(payload){delivered.push(payload);return true;},async waitForIdle(){return {anyVisibleDelivered:true};},getQueuedCounts(){return {final:delivered.length,tool:0,block:0};}}};
  const event={ctx:{Provider:'feishu',RawBody:'MyWellife 查询任务',BodyForAgent:'MyWellife 查询任务',SenderId:'fictional-owner',NativeChannelId:'fictional-chat',AccountId:'fictional-account',MessageSid:'fictional-message',ChatType:'direct'},sendPolicy:'allow'};
  return {handler,hook,event,calls,delivered,logs,dir,closeSDKRun(runId){closedRuns.add(runId);},get retained(){return retained;},get bindings(){return bindings;},fromBindings(value,overrides={}){return factory.create({...runContext,...overrides,toolBindings:value,assertInvocationCurrent(){}});},additionalRegistration(loaded=plugin){loaded.register({runContext:scratch,pluginConfig:{},registerTool(value){factory=value;},on(){}});}};
}

test('independently prepared registration reaches only the original bound HTTP transport through host JSON exchange',async t=>{
  const f=await fixture(t,async tool=>{
    assert.ok(tool,'prepared registration must expose the current business tool');
    await tool.execute('separate-module',{operation:'command',action:'stock.query',payload:{}});
  },plugin,{cloneBindings:true});
  const prepared=(await import('../index.mjs?separate-prepared-json-regression')).default;
  f.additionalRegistration(prepared);
  await f.handler(f.event,f.hook);
  assert.equal(f.calls.length,1);
  assert.equal(f.calls[0].body.sender_id,'fictional-owner');
  assert.equal(f.fromBindings(structuredClone(f.bindings)),null);
});

test('cancelling a queued tool request prevents the original ingress from performing its effect',async t=>{
  const controller=new AbortController();
  const f=await fixture(t,async tool=>{
    const pending=tool.execute('cancel-queued',{operation:'command',action:'stock.query',payload:{}},controller.signal);
    controller.abort();
    await assert.rejects(pending);
  },plugin,{cloneBindings:true});
  await f.handler(f.event,f.hook);
  assert.equal(f.calls.length,0);
});

test('terminal child with readable stale scratch cannot start a queued backend request',async t=>{
  let pending;
  const f=await fixture(t,async(tool,params)=>{
    pending=tool.execute('terminal',{operation:'command',action:'stock.query',payload:{}}).catch(()=>{});
    f.closeSDKRun(params.runId);
    await new Promise(resolve=>setTimeout(resolve,40));
    return {payloads:[{text:'fictional terminated child'}]};
  },plugin,{cloneBindings:true});
  await f.handler(f.event,f.hook);await pending;
  assert.equal(f.calls.length,0,'readable JSON after terminal must not authorize another effect');
});

test('revoking the original native turn rejects a pending child request before HTTP access',async t=>{
  let revoked=false;
  const f=await fixture(t,async tool=>{
    const pending=tool.execute('revoke-queued',{operation:'command',action:'stock.query',payload:{}});
    revoked=true;
    await assert.rejects(pending,/closed_turn/);
  },plugin,{cloneBindings:true});
  f.hook.turnAdoption.assertCurrent=()=>{if(revoked)throw new Error('closed_turn');};
  await f.handler(f.event,f.hook);
  assert.equal(f.calls.length,0);
  assert.equal(f.delivered.length,0);
});

test('a completed child cancels its pending backend request before waiting for the ingress pump',async t=>{
  let release,toolPending;
  const hold=new Promise(resolve=>{release=resolve;});
  const f=await fixture(t,async tool=>{
    toolPending=tool.execute('held',{operation:'command',action:'stock.query',payload:{}}).catch(()=>{});
    await new Promise(resolve=>setTimeout(resolve,40));
    return {payloads:[{text:'fictional child completed'}]};
  },plugin,{waitForBackend:hold});
  try{
    const complete=await Promise.race([f.handler(f.event,f.hook).then(()=>true),new Promise(resolve=>setTimeout(()=>resolve(false),500))]);
    assert.equal(complete,true,'child termination must settle without waiting for the remote backend');
    await toolPending;
  }finally{release();}
});

test('large business results survive host per-value JSON limits without losing preview data',async t=>{
  const value='x'.repeat(270000);
  const f=await fixture(t,async tool=>{
    const response=await tool.execute('large',{operation:'command',action:'stock.query',payload:{}});
    assert.equal(JSON.parse(response.content[0].text).result.value,value);
  },plugin,{backendValue:value});
  await f.handler(f.event,f.hook);
  assert.equal(f.calls.length,1);
  assert.equal(f.logs.some(value=>value.includes('outcome=failed')),false);
});

test('SDK rejection exposes only fixed operational stages and a generic user response',async t=>{
  const f=await fixture(t,async()=>{throw new Error('fictional-private-error /private/fictional-path');});
  await f.handler(f.event,f.hook);
  assert.ok(f.logs.includes('mywellife stage=sdk_call outcome=failed'));
  assert.equal(f.logs.some(value=>value.includes('fictional')||value.includes('DEBUG')),false);
  assert.equal(f.calls.length,0);
  assert.equal(f.delivered.length,1);
});

test('SDK snapshot cloning preserves the current business exchange',async t=>{
  const f=await fixture(t,async tool=>{
    assert.ok(tool);
    await tool.execute('snapshot-query',{operation:'command',action:'stock.query',payload:{}});
  },plugin,{cloneBindings:true});
  await f.handler(f.event,f.hook);
  assert.equal(f.calls.length,1,'the SDK snapshot must reach the current bound backend query');
  assert.equal(f.fromBindings(structuredClone(f.bindings)),null,'settled binding cannot open a new tool');
  await assert.rejects(f.retained.execute('expired',{operation:'command',action:'stock.query',payload:{}}),/closed_turn/);
});

test('cloned exchange cannot cross SDK agent or session or accept extra binding fields',async t=>{
  const f=await fixture(t,async(tool,params)=>{
    const clone=structuredClone(f.bindings);
    assert.equal(f.fromBindings(clone,{agentId:'other-agent'}),null);
    assert.equal(f.fromBindings(clone,{sessionId:'other-session'}),null);
    assert.equal(f.fromBindings(clone,{agentId:undefined}),null);
    assert.equal(f.fromBindings(clone,{sessionId:undefined}),null);
    assert.equal(f.fromBindings({'mywellife.ingress':{...clone['mywellife.ingress'],extra:true}}),null);
    let reloadedFactory;
    const reloaded=(await import('../index.mjs?fictional-reload-snapshot')).default;
    reloaded.register({pluginConfig:{},registerTool(value){reloadedFactory=value;},on(){}});
    assert.equal(reloadedFactory.create({agentId:params.agentId,sessionId:params.sessionId,toolBindings:clone,assertInvocationCurrent(){}}),null);
    assert.ok(f.fromBindings(clone));
    await tool.execute('same-run',{operation:'command',action:'stock.query',payload:{}});
  },plugin,{cloneBindings:true});
  await f.handler(f.event,f.hook);
  assert.equal(f.calls.length,1);
});

test('bound task and outcome commands reach the isolated service',async t=>{
  const actions=['task-create','task-edit','project-create','project-edit','idea-edit','postpone',
    'rule-hold','rule-resume','web.query','goals.history.query','summary.confirm'];
  for(const action of actions){
    const f=await fixture(t,async tool=>{
      await tool.execute('task',{operation:'command',action,payload:{id:1}});
    });
    await f.handler(f.event,f.hook);
    assert.equal(f.calls.length,1);
    assert.equal(f.calls[0].body.action,action);
  }
});

test('trusted ingress closes exact identity over distinct stable business subrequests',async t=>{
  const f=await fixture(t,async(tool)=>{
    const a={operation:'command',action:'workspace.query',payload:{}};
    await tool.execute('1',a);await tool.execute('2',{operation:'command',action:'stock.query',payload:{}});await tool.execute('3',a);
  });
  assert.equal((await f.handler(f.event,f.hook)).handled,true);
  assert.equal(f.calls.length,3);assert.equal(f.calls[0].body.sender_id,'fictional-owner');assert.equal(f.calls[0].body.chat_type,'p2p');
  assert.equal(f.calls[0].body.request_id,f.calls[2].body.request_id);assert.notEqual(f.calls[0].body.request_id,f.calls[1].body.request_id);
  await assert.rejects(f.retained.execute('late',{operation:'command',action:'workspace.query',payload:{}}),/closed_turn/);
});

test('unbound, group, missing identity and denied delivery never access business transport',async t=>{
  const f=await fixture(t,async()=>assert.fail('must not start model'));
  for(const changes of [{SenderId:'other'},{ChatType:'group'},{MessageSid:undefined}])await f.handler({...f.event,ctx:{...f.event.ctx,...changes}},f.hook);
  await f.handler({...f.event,sendPolicy:'deny'},f.hook);
  assert.equal(f.calls.length,0);
  assert.equal(await f.handler({...f.event,ctx:{...f.event.ctx,RawBody:'Other bot work',BodyForAgent:'Other bot work'}},f.hook),undefined);
});

test('business parameters cannot provide identity, routes, file paths or implicit confirmation',async t=>{
  const f=await fixture(t,async tool=>{
    await assert.rejects(tool.execute('1',{operation:'upload',attachment:1,path:'/etc/passwd'}),/business_fields_only/);
    await assert.rejects(tool.execute('2',{operation:'command',action:'workspace.query',payload:{},sender_id:'other'}),/business_fields_only/);
    await assert.rejects(tool.execute('3',{operation:'confirm',preview_id:'made-up-preview'}),/explicit_preview_confirmation_required/);
    await assert.rejects(tool.execute('4',{operation:'send_artifact',artifact_id:'arbitrary'}),/current_generated_artifact_required/);
  });
  await f.handler(f.event,f.hook);assert.equal(f.calls.length,0);
});

test('only attachment from the current bound message may be read',async t=>{
  const f=await fixture(t,async tool=>{
    await tool.execute('upload',{operation:'upload',attachment:1});
    await assert.rejects(tool.execute('wrong',{operation:'upload',attachment:2}),/current_attachment_required/);
  });
  const path=join(f.dir,'fictional.xlsx');await writeFile(path,Buffer.from('fictional xlsx bytes'));
  await f.handler({...f.event,ctx:{...f.event.ctx,media:[{path}]}},f.hook);
  assert.equal(f.calls.length,1);assert.equal(f.calls[0].headers['x-feishu-message-id'],'fictional-message');
});

test('installed 2026.10.10 SDK run projections preserve the data-only factory binding', {skip:!process.env.MYWELLIFE_OPENCLAW_ROOT}, async t=>{
  const root=process.env.MYWELLIFE_OPENCLAW_ROOT;
  const {r:foreground,t:attempt}=await import(pathToFileURL(join(root,'dist/attempt-tool-run-context-CApUBVN8.mjs')));
  const f=await fixture(t,async(tool,params)=>{
    const projected=foreground({...params,agentId:'isolated-fixture'},undefined);
    const toolContext=attempt(projected);
    assert.equal(projected.toolBindings,params.toolBindings);
    assert.equal(toolContext.toolBindings,params.toolBindings);
    assert.equal(toolContext.toolBindings['mywellife.ingress'],params.toolBindings['mywellife.ingress']);
    await tool.execute('sdk-projection',{operation:'command',action:'workspace.query',payload:{}});
  });
  await f.handler(f.event,f.hook);assert.equal(f.calls.length,1);
});

test('negative, quoted, prepared-only and combined confirmation text cannot authorize writes',async t=>{
  const token='a'.repeat(32);
  const f=await fixture(t,async tool=>{
    await assert.rejects(tool.execute('confirm',{operation:'confirm',preview_id:token}),/explicit_preview_confirmation_required/);
  });
  for(const raw of [`MyWellife 不要确认 ${token}，先解释`,`MyWellife “确认 ${token}”`,`MyWellife 确认 ${token} 然后删除任务`,undefined]){
    await f.handler({...f.event,ctx:{...f.event.ctx,RawBody:raw,BodyForAgent:`MyWellife 确认 ${token}`}},f.hook);
  }
  assert.equal(f.calls.length,0);
});

test('only exact positive raw confirmation is submitted through the fixed mutation slot',async t=>{
  const token='a'.repeat(32);
  const f=await fixture(t,async tool=>{await tool.execute('confirm',{operation:'confirm',preview_id:token});});
  await f.handler({...f.event,ctx:{...f.event.ctx,RawBody:`MyWellife 确认 ${token}`}},f.hook);
  assert.equal(f.calls.length,1);assert.equal(f.calls[0].body.request_id,'fictional-message-operation');
});

test('pending staging, mismatched message facts and deprecated paths cannot be uploaded',async t=>{
  const f=await fixture(t,async tool=>{
    await assert.rejects(tool.execute('upload',{operation:'upload',attachment:1}),/current_attachment_required/);
  });
  for(const changes of [{MediaPath:'/etc/passwd'},{mediaStagingPending:true,media:[{path:'/etc/passwd'}]},{media:[{path:'/etc/passwd',messageId:'other-message'}]}])await f.handler({...f.event,ctx:{...f.event.ctx,...changes}},f.hook);
  assert.equal(f.calls.length,0);
});

test('generated workbook uses only fixed dispatcher and private temporary file until settled',async t=>{
  const f=await fixture(t,async tool=>{
    await tool.execute('generate',{operation:'command',action:'exports.generate',payload:{queries:[]}});
    await tool.execute('send',{operation:'send_artifact',artifact_id:'fictional-generated-artifact'});
  });
  let sentPath;
  f.hook.dispatcher.waitForIdle=async()=>{
    const media=f.delivered.find(value=>value.mediaUrl);
    if(media){sentPath=media.mediaUrl;assert.equal((await readFile(sentPath)).toString(),'PK-fictional-workbook');assert.equal('target' in media,false);}
    return {anyVisibleDelivered:true};
  };
  await f.handler(f.event,f.hook);
  assert.equal(f.calls.length,2);assert.equal(f.delivered.length,1);
  assert.ok(sentPath);await assert.rejects(access(sentPath));
});

test('uncertain dispatcher settlement never triggers a second final send',async t=>{
  const f=await fixture(t,async()=>{});
  f.hook.dispatcher.waitForIdle=async()=>({anyVisibleDelivered:false,hasPendingDelivery:true});
  const outcome=await f.handler(f.event,f.hook);
  assert.equal(f.delivered.length,1);assert.equal(outcome.queuedFinal,true);
});

test('one mutation slot stays stable across reparsed replay and canonical read fields',async t=>{
  let round=0;
  const f=await fixture(t,async tool=>{
    await tool.execute('write',{operation:'command',action:'idea',payload:{text:round++?'different reparse':'first interpretation'}});
  });
  await f.handler(f.event,f.hook);await f.handler(f.event,f.hook);
  assert.equal(f.calls[0].body.request_id,'fictional-message-operation');
  assert.equal(f.calls[1].body.request_id,f.calls[0].body.request_id);
});

test('dedicated workspace factory registration recognizes its current business exchange',async t=>{
  const f=await fixture(t,async tool=>{
    assert.ok(tool,'second registry factory must accept trusted initiating registry capability');
    await tool.execute('second-registry',{operation:'command',action:'workspace.query',payload:{}});
  });
  f.additionalRegistration();
  await f.handler(f.event,f.hook);assert.equal(f.calls.length,1);
});

test('real file-shaped unprefixed body is previewed only after explicit bound import intent',async t=>{
  let round=0;
  const f=await fixture(t,async tool=>{
    if(round++===0)await tool.execute('await',{operation:'await_upload'});
    else await tool.execute('file',{operation:'upload',attachment:1});
  });
  const path=join(f.dir,'template.xlsx');await writeFile(path,Buffer.from('fictional workbook transport'));
  const file={...f.event,ctx:{...f.event.ctx,RawBody:'[File: template.xlsx]',BodyForAgent:'[File: template.xlsx]',MessageSid:'fictional-file',media:[{path,messageId:'fictional-file'}]}};
  assert.equal(await f.handler(file,f.hook),undefined);
  await f.handler({...f.event,ctx:{...f.event.ctx,RawBody:'MyWellife 导入工作簿'}},f.hook);
  assert.equal((await f.handler(file,f.hook)).handled,true);
  assert.equal(f.calls.length,1);assert.equal(f.calls[0].headers['x-feishu-message-id'],'fictional-file');
  assert.equal(await f.handler({...file,ctx:{...file.ctx,MessageSid:'fictional-next',media:[{path,messageId:'fictional-next'}]}},f.hook),undefined);
});

test('waiting import never claims unbound, wrong chat/account/group or expired attachments',async t=>{
  t.mock.timers.enable({apis:['Date'],now:1000000});
  const f=await fixture(t,async tool=>{await tool.execute('await',{operation:'await_upload'});});
  await f.handler({...f.event,ctx:{...f.event.ctx,RawBody:'MyWellife 导入工作簿'}},f.hook);
  const file={...f.event,ctx:{...f.event.ctx,RawBody:'[File: template.xlsx]',BodyForAgent:'[File: template.xlsx]',media:[{path:'/missing/template.xlsx'}]}};
  for(const changes of [{SenderId:'other'},{NativeChannelId:'other'},{AccountId:'other'},{ChatType:'group'}])assert.equal(await f.handler({...file,ctx:{...file.ctx,...changes}},f.hook),undefined);
  t.mock.timers.tick(300001);
  assert.equal(await f.handler(file,f.hook),undefined);assert.equal(f.calls.length,0);
});

test('explicit cancellation closes the waiting attachment scope',async t=>{
  let round=0;
  const f=await fixture(t,async tool=>{await tool.execute('state',{operation:round++?'cancel_upload':'await_upload'});});
  await f.handler({...f.event,ctx:{...f.event.ctx,RawBody:'MyWellife 导入工作簿'}},f.hook);
  await f.handler({...f.event,ctx:{...f.event.ctx,RawBody:'MyWellife 取消导入',MessageSid:'fictional-cancel'}},f.hook);
  assert.equal(await f.handler({...f.event,ctx:{...f.event.ctx,RawBody:'[File: template.xlsx]',BodyForAgent:'[File: template.xlsx]',media:[{path:'/missing/template.xlsx'}]}},f.hook),undefined);
  assert.equal(f.calls.length,0);
});

test('concurrent same-session inputs retain their exact independent message closures',async t=>{
  let arrived=0,release;
  const both=new Promise(resolve=>{release=resolve;});
  const f=await fixture(t,async(tool,params)=>{
    if(++arrived===2)release();await both;
    await tool.execute('query',{operation:'command',action:'stock.query',payload:{cutoff:params.prompt.endsWith('A')?'2026-01-01':'2026-02-01'}});
  });
  await Promise.all(['A','B'].map(suffix=>f.handler({...f.event,ctx:{...f.event.ctx,SessionKey:'fictional-same-session',MessageSid:'fictional-message-'+suffix,RawBody:'MyWellife '+suffix}},f.hook)));
  assert.equal(f.calls.length,2);
  for(const call of f.calls)assert.equal(call.body.request_id.startsWith('fictional-message-'+(call.body.payload.cutoff==='2026-01-01'?'A':'B')+'-'),true);
});

test('aborted current input cannot make a business request or send a result',async t=>{
  const controller=new AbortController();
  const f=await fixture(t,async tool=>{
    controller.abort();
    await assert.rejects(tool.execute('cancelled',{operation:'command',action:'workspace.query',payload:{}}));
  });
  await f.handler(f.event,{...f.hook,abortSignal:controller.signal});
  assert.equal(f.calls.length,0);assert.equal(f.delivered.length,0);
  assert.equal(f.fromBindings(structuredClone(f.bindings)),null);
});
