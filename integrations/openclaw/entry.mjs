import {defineToolPlugin} from 'openclaw/plugin-sdk/tool-plugin';
import {readFileSync} from 'node:fs';
import bridge from './index.mjs';

// The authoring helper currently creates v1 factories. Keep its public metadata
// and use registerTool(contextVersion:2) explicitly for live invocation fencing.
const manifest=JSON.parse(readFileSync(new URL('./openclaw.plugin.json',import.meta.url),'utf8'));
const entry=defineToolPlugin({id:manifest.id,name:manifest.name,
  description:'Current bound MyWellife intent through trusted Feishu ingress.',
  configSchema:manifest.configSchema,
  tools:tool=>[tool({name:'mywellife_business',description:'Current bound MyWellife business intent.',parameters:{type:'object'},factory:()=>null})]});
entry.register=bridge.register;
export default entry;
