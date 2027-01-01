# Jarvis on k3s

For a single machine, `docker compose up -d` is simpler. Use this if you already run k3s.

```bash
docker build -t localhost:5000/jarvis:latest . && docker push localhost:5000/jarvis:latest
kubectl create namespace jarvis
kubectl -n jarvis create secret generic jarvis-env --from-file=.env
# put your own folder in place of /CHANGE/ME in jarvis.yaml, and your own name in ingress.yaml
kubectl apply -f deploy/kubernetes/jarvis.yaml -f deploy/kubernetes/ingress.yaml
```

After a change in `.env`, make the secret again and run `kubectl -n jarvis rollout restart deployment/jarvis`.

`manage-deployments.yaml` is only needed when Jarvis may restart other things in the cluster.
