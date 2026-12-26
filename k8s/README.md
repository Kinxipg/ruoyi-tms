# TMS 运输管理系统 · Kubernetes (k3s) 集群部署清单

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `namespace.yaml` | 创建命名空间 `ruoyi-demo` |
| `configmap.yaml` | 非敏感配置：DB URL、Redis 地址、上传目录 |
| `secret.yaml` | 口令与 JWT 密钥（演示用） |
| `db-init-configmap.yaml` | 数据库初始化 SQL 的 ConfigMap（由 `kubectl create configmap` 生成） |
| `mysql.yaml` | MySQL 8.4 StatefulSet + 无头 Service + PVC |
| `redis.yaml` | Redis 7.4 Deployment + Service |
| `ruoyi-deployment.yaml` | ruoyi-admin Deployment（2 副本、探针、requests/limits） |
| `ruoyi-service.yaml` | ruoyi-admin NodePort Service（30080） |
| `ruoyi-hpa.yaml` | HPA（CPU 50%，2~6 副本） |
| `load-test-job.yaml` | 集群内压测 Job |
| `Dockerfile` | ruoyi-admin 运行镜像构建文件 |

## 部署顺序

```bash
# 1. 创建集群（1 server + 2 agent；本机无 LB 时通过 kubectl port-forward 访问）
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml -f k8s/secret.yaml -f k8s/db-init-configmap.yaml
kubectl apply -f k8s/mysql.yaml -f k8s/redis.yaml
kubectl -n ruoyi-demo wait --for=condition=Ready pod/mysql-0 --timeout=300s
kubectl apply -f k8s/ruoyi-deployment.yaml -f k8s/ruoyi-service.yaml -f k8s/ruoyi-hpa.yaml
kubectl -n ruoyi-demo rollout status deployment/ruoyi-admin --timeout=300s
# 2. 压测
kubectl apply -f k8s/load-test-job.yaml
kubectl -n ruoyi-demo get hpa ruoyi-admin-hpa -w
```

数据库初始化由 MySQL 容器首次启动时自动执行 `/docker-entrypoint-initdb.d` 下的 SQL
（`db-init-configmap.yaml` 由 `ruoyi-vue/sql/*.sql` 与 `sql/*.sql` 生成）。
