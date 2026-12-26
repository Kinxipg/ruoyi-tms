module.exports = {
  // H5 开发服务端口（后端 8082、管理端 8090，移动端固定 8091）
  devServer: {
    port: process.env.PORT || 8091,
    host: '0.0.0.0',
    hot: true,
    disableHostCheck: true
  }
}
