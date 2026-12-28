import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { runInNewContext } from 'node:vm'

const src = resolve(process.argv[2], 'apps/app-frontend')
const local = createRequire(resolve(src, 'package.json'))
const ts = local('typescript')
const vue = local('vue')
const storage = new Map()
const vars = new Map()
const route = vue.reactive({ name: 'Discover content' })
const theme = vue.reactive({ active: 'dark' })
const style = {
	setProperty: (key, value) => vars.set(key, value),
	removeProperty: (key) => vars.delete(key),
}
const source = readFileSync(resolve(src, 'src/composables/use-launch-appearance.ts'), 'utf8')
const compiled = ts.transpileModule(source, {
	compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText

function load() {
	const exports = {}
	const modules = {
		vue,
		'vue-router': { useRoute: () => route },
		'./use-theme': { useTheme: () => theme },
		'@vueuse/core': {
			useStorage(key, value) {
				const setting = vue.ref(storage.get(key) ?? value)
				vue.watch(setting, (next) => storage.set(key, next), { flush: 'sync' })
				return setting
			},
		},
	}
	runInNewContext(compiled, { exports, require: (id) => modules[id], document: { documentElement: { style } } })
	return exports
}

const settings = load()
const scope = vue.effectScope()
scope.run(settings.useLaunchAppearance)
assert.equal(settings.showHostingTab.value, true)
assert.equal(vars.size, 0)
settings.showHostingTab.value = false
settings.accent.value = '#2367ef'
await vue.nextTick()
const custom = vars.get('--color-brand')
assert.ok(custom)
assert.equal(load().showHostingTab.value, false)
settings.showHostingTab.value = true
assert.equal(load().showHostingTab.value, true)
assert.equal(load().accent.value, '#2367ef')
route.name = 'CurseForge'
await vue.nextTick()
assert.notEqual(vars.get('--color-brand'), custom)
assert.equal(vars.get('--color-brand'), settings.accentPalette('#f16436', false)['--color-brand'])
route.name = 'Discover content'
await vue.nextTick()
assert.equal(vars.get('--color-brand'), custom)
theme.active = 'light'
await vue.nextTick()
assert.equal(vars.get('--color-brand'), settings.accentPalette('#2367ef', true)['--color-brand'])
settings.accent.value = ''
await vue.nextTick()
assert.equal(vars.size, 0)
scope.stop()

const luminance = (rgb) => rgb.map((value) => {
	const v = value / 255
	return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
}).reduce((sum, channel, index) => sum + channel * [0.2126, 0.7152, 0.0722][index], 0)
for (const hex of ['#000000', '#ffffff', '#f16436', '#00ff00', '#0000ff', '#ff0000', '#888888']) {
	for (const light of [true, false]) {
		const palette = settings.accentPalette(hex, light)
		const value = luminance(palette['--color-brand'].match(/\d+/g).map(Number))
		const surface = luminance(light ? [221, 221, 221] : [66, 68, 74])
		const contrast = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
		assert.ok(contrast(value, surface) >= 4.5)
		assert.ok(contrast(value, light ? 1 : 0) >= 4.5)
	}
}
console.log('Appearance: defaults, storage roundtrip, route override, reset and contrast passed')
