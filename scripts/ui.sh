set -u
NS=$(kubectl get svc -A -o jsonpath='{range .items[?(@.metadata.name=="kps-prometheus")]}{.metadata.namespace}{end}')
pf() { while true; do kubectl -n "$1" port-forward "svc/$2" "$3" >/dev/null 2>&1; sleep 2; done & }
pf argocd argocd-server 8080:443
pf "$NS" kps-grafana 3000:80
pf "$NS" kps-prometheus 9090:9090
pf "$NS" kps-alertmanager 9093:9093
echo "Argo CD       https://localhost:8080"
echo "Grafana       http://localhost:3000"
echo "Prometheus    http://localhost:9090"
echo "Alertmanager  http://localhost:9093"
echo "Running. Ctrl-C stops all."
trap 'kill 0' INT TERM EXIT
wait
