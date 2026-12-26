module.exports = {
  presets: [
    [
      '@vue/app',
      {
        useBuiltIns: process.env.UNI_PLATFORM === 'h5' ? 'usage' : 'entry'
      }
    ]
  ]
}
