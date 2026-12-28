import { writeFileSync } from 'node:fs'
import { setTimeout as sleep } from 'node:timers/promises'

const [port, output] = process.argv.slice(2)
const endpoint = 'http://127.0.0.1:' + port
const urls = new Set()
let target
let diagnostic = 'No response'
for (let i = 0; i < 20; i++) {
	try {
		const response = await fetch(endpoint + '/json/list', { signal: AbortSignal.timeout(2000) })
		const pages = await response.json()
		diagnostic = pages.map((item) => [item.type, new URL(item.url).hostname]).join(',') || 'No targets'
		target = pages.find((item) => item.type === 'page' && new URL(item.url).hostname === 'tauri.localhost')
		if (target) break
	} catch (error) {
		diagnostic = error.cause?.code || error.name
		// WebView2 can take a few seconds to expose its local test endpoint.
	}
	await sleep(500)
}
if (!target) throw new Error('HM Launch WebView2 target not found: ' + diagnostic)
const address = new URL(target.webSocketDebuggerUrl)
if (address.protocol !== 'ws:' || !['localhost', '127.0.0.1'].includes(address.hostname) || address.port !== port) {
	throw new Error('Unexpected WebView2 debugging address')
}
address.hostname = '127.0.0.1'
const socket = new WebSocket(address)
socket.addEventListener('open', () => socket.send(JSON.stringify({ id: 1, method: 'Network.enable' })))
socket.addEventListener('message', (event) => {
	const message = JSON.parse(event.data)
	if (message.error) throw new Error('WebView2 inspection failed')
	if (message.id === 1) socket.send(JSON.stringify({ id: 2, method: 'Page.reload', params: { ignoreCache: true } }))
	if (message.method === 'Network.requestWillBeSent') {
		const url = new URL(message.params.request.url)
		if (['http:', 'https:'].includes(url.protocol)) urls.add(url.origin + url.pathname)
	}
})
await sleep(12000)
socket.close()
writeFileSync(output, JSON.stringify([...urls].map((url) => ({ url }))), { flag: 'wx' })
