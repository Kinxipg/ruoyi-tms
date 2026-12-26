# ruoyi-admin 后端运行镜像
FROM eclipse-temurin:8-jre-alpine
ENV TZ=Asia/Shanghai
RUN apk add --no-cache fontconfig ttf-dejavu libgcc libstdc++
WORKDIR /home/ruoyi
RUN mkdir -p /home/ruoyi/logs /home/ruoyi/uploadPath
COPY ruoyi-vue/ruoyi-admin/target/ruoyi-admin.jar /home/ruoyi/ruoyi-admin.jar
EXPOSE 8080
ENV JAVA_OPTS="-Djava.awt.headless=true -Duser.timezone=Asia/Shanghai -Xms128m -Xmx256m"
ENTRYPOINT ["sh", "-c", "exec java $JAVA_OPTS -jar /home/ruoyi/ruoyi-admin.jar"]
