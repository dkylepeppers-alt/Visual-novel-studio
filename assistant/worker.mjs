// One disposable Pi loop per turn. Only the Python host can reach a provider or read Studio data.
import { createInterface } from 'node:readline'
import { agentLoop } from '@earendil-works/pi-agent-core'
import { createAssistantMessageEventStream } from '@earendil-works/pi-ai'

const input = createInterface({input: process.stdin, terminal: false})
const lines = input[Symbol.asyncIterator]()
const read = async () => JSON.parse((await lines.next()).value)
const {version, run, request} = await read()
if (version !== 1) throw Error('Unsupported protocol')
const send = data => process.stdout.write(JSON.stringify({version, run, ...data}) + '\n')
async function rpc(data) {
  send(data)
  const reply = await read()
  if (reply.version !== version || reply.run !== run) throw Error('Unexpected response')
  return reply.value
}

const inspect = {
  name: 'inspect', label: 'Inspect frames', description: 'Read selected frame details',
  parameters: {type:'object', properties:{ids:{type:'array',items:{type:'string'},minItems:1,maxItems:12}},
    required:['ids'], additionalProperties:false},
  async execute(_, {ids}) {
    const frames = await rpc({op:'inspect', ids})
    return {content:[{type:'text',text:JSON.stringify(frames)}],details:{}}
  }
}

// Text profiles share a JSON action protocol, including profiles without native tool calls.
let turn = 0
async function complete(model, context) {
  const value = await rpc({op:'model', messages:context.messages.map(m => ({
    role:m.role, content:m.content
  }))})
  const tool = Array.isArray(value.inspect)
  const message = {
    role:'assistant', api:model.api, provider:model.provider, model:model.id,
    timestamp:Date.now(), stopReason:tool?'toolUse':'stop',
    content:tool ? [{type:'toolCall',id:'read'+(++turn),name:'inspect',arguments:{ids:value.inspect}}]
                 : [{type:'text',text:JSON.stringify(value)}]
  }
  const stream = createAssistantMessageEventStream()
  stream.push({type:'done',reason:message.stopReason,message})
  stream.end()
  return stream
}
const config = {model:{id:'studio',api:'studio',provider:'studio'},convertToLlm:messages=>messages}
const prompt = {role:'user',timestamp:Date.now(),content:[{type:'text',text:JSON.stringify(request)}]}
try {
  const loop = agentLoop([prompt], {messages:[],tools:[inspect],systemPrompt:''}, config, undefined, complete)
  for await (const event of loop) {
    if (event.type === 'agent_end') {
      const last = event.messages.at(-1)
      if (last.role !== 'assistant' || last.stopReason !== 'stop') throw Error('Incomplete turn')
      send({op:'finish',value:JSON.parse(last.content[0].text)})
    }
  }
} finally {
  input.close()
}
