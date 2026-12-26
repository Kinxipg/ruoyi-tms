// Node 22+ 移除了 util.isRegExp / util.isArray 等遗留 API，
// 而 uni-app 2.x 微信小程序构建链里的 postcss-urlrewrite 仍在调用它们
// （@dcloudio/uni-cli-shared/lib/url-loader.js 只在小程序平台构建时加载）。
// 用法：NODE_OPTIONS="--require ./scripts/node-legacy-util.cjs" ...
const util = require('util')

const shims = {
  isArray: (v) => Array.isArray(v),
  isBoolean: (v) => typeof v === 'boolean',
  isBuffer: (v) => Buffer.isBuffer(v),
  isDate: (v) => util.types.isDate(v),
  isError: (v) => v instanceof Error || util.types.isNativeError(v),
  isFunction: (v) => typeof v === 'function',
  isNull: (v) => v === null,
  isNullOrUndefined: (v) => v == null,
  isNumber: (v) => typeof v === 'number',
  isObject: (v) => typeof v === 'object' && v !== null,
  isPrimitive: (v) => v === null || (typeof v !== 'object' && typeof v !== 'function'),
  isRegExp: (v) => util.types.isRegExp(v),
  isString: (v) => typeof v === 'string',
  isSymbol: (v) => typeof v === 'symbol',
  isUndefined: (v) => v === undefined
}

for (const name of Object.keys(shims)) {
  if (typeof util[name] !== 'function') {
    Object.defineProperty(util, name, { value: shims[name], configurable: true, writable: true })
  }
}
