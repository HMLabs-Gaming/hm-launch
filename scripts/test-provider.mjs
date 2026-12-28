import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { runInNewContext } from 'node:vm'

const src = resolve(process.argv[2], 'apps/app-frontend')
const local = createRequire(resolve(src, 'package.json'))
const ts = local('typescript')
const vue = local('vue')
const { parse, compileScript } = local('vue/compiler-sfc')
const { renderToString } = local('vue/server-renderer')
function compile(path) {
	const filename = resolve(src, path)
	const { descriptor, errors } = parse(readFileSync(filename, 'utf8'), { filename })
	assert.deepEqual(errors, [])
	const script = compileScript(descriptor, { id: 'fixture', inlineTemplate: true })
	return ts.transpileModule(script.content, {
		compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
	}).outputText
}
const discover = compile('src/features/browse/pages/DiscoverPage.vue')
const curseforge = compile('src/features/curseforge/CurseForgePage.vue')

async function render(available) {
	const calls = []
	const exports = {}
	const modules = {
		vue,
		'@modrinth/ui': {
			defineMessages: (messages) => messages,
			useVIntl: () => ({ formatMessage: (message) => message.defaultMessage }),
			Button: { template: '<button><slot /></button>' },
			ToolbarTabs: {
				props: ['modelValue', 'tabs'],
				setup(props) {
					assert.equal(props.modelValue, 'CurseForge')
					assert.equal(props.tabs[0].to.params.projectType, 'modpack')
					return () => vue.h('nav', props.tabs.map(tab => tab.label).join(' '))
				},
			},
		},
		'@tanstack/vue-query': {
			useQueryClient: () => ({}),
			useMutation: () => ({ isPending: vue.ref(false), error: vue.ref(null) }),
			useQuery(options) {
				const config = vue.unref(options)
				const key = config.queryKey[1]
				if (config.enabled !== false) calls.push(key)
				const data = key === 'available' ? available : key === 'search' ? [
					{ id: 21, name: 'Local fixture', summary: 'Test search result' },
				] : []
				return { data: vue.ref(data), isFetching: vue.ref(false), isPending: vue.ref(false), error: vue.ref(null) }
			},
		},
		'vue-router': {
			useRoute: () => ({ name: 'CurseForge', params: { kind: 'modpack' }, query: {} }),
			useRouter: () => ({}),
		},
		'@/features/instances/queries': { instanceListQueryOptions: () => ({ queryKey: ['instances', 'list'] }) },
		'@/platform/app-lib/curseforge/commands': {},
		'@/composables/use-launch-appearance': { accent: vue.ref('') },
	}
	runInNewContext(curseforge, { exports, require: (id) => modules[id] })
	const page = exports.default
	runInNewContext(discover, { exports, require: (id) => modules[id] })
	const app = vue.createSSRApp(exports.default)
	app.component('RouterView', {
		setup(_, { slots }) {
			return () => slots.default({ Component: page, route: modules['vue-router'].useRoute() })
		},
	})
	const html = await renderToString(app)
	assert.match(html, /Modrinth CurseForge/)
	if (available) {
		assert.match(html, /Local fixture/)
		assert.ok(calls.includes('search'))
	} else {
		assert.match(html, /No key is configured/)
		assert.doesNotMatch(html, /Local fixture/)
		assert.ok(!calls.includes('search') && !calls.includes('files'))
	}
}

await render(false)
await render(true)
console.log('CurseForge page: no-key guard and mocked results passed')
