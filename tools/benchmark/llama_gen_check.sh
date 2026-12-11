#!/usr/bin/env bash
# One question to a GGUF model through the llama.cpp server (the way the product uses it): the server runs under `timeout`, so it ends on its own; prints the answer and the decode rate.
#   tools/benchmark/llama_gen_check.sh <llama-server> <model.gguf> <port> "<question>"
set -uo pipefail
server="$1"; model="$2"; port="$3"; question="$4"
timeout 90 "$server" -m "$model" --host 127.0.0.1 --port "$port" -c 2048 -t "${THREADS:-4}" > "gen_server_${port}.log" 2>&1 &
pid=$!
ready=0
for i in $(seq 1 80); do
  if curl -fs -m 2 "http://127.0.0.1:${port}/health" > /dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
if [ "$ready" != "1" ]; then echo "server not ready after 80 s"; tail -5 "gen_server_${port}.log"; exit 1; fi
body=$(python3 -c "import json,sys; print(json.dumps({'messages':[{'role':'user','content':sys.argv[1]}],'max_tokens':32,'temperature':0}))" "$question")
resp=$(curl -fs -m 100 -H 'Content-Type: application/json' -d "$body" "http://127.0.0.1:${port}/v1/chat/completions")
python3 -c "
import json,sys
d=json.loads(sys.argv[1]); t=(d.get('choices') or [{}])[0].get('message',{}).get('content','')
print(json.dumps({'text':t[:160],'tokens':(d.get('usage') or {}).get('completion_tokens'),'predicted_per_second':(d.get('timings') or {}).get('predicted_per_second'),'non_empty':bool(t.strip())}, ensure_ascii=False))
" "$resp"
wait "$pid" 2> /dev/null
exit 0
