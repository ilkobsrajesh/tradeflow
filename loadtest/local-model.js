// Load on the local model through the gateway. Started by scripts/load-test.sh, which puts the rule texts in place of RULES_JSON.
// Each virtual user (VU) is one client that sends its next question as soon as the last one is answered.
import http from 'k6/http';
import { sleep } from 'k6';
import { Trend, Counter, Rate } from 'k6/metrics';

const RULES = RULES_JSON;
const SIZE = __ENV.SIZE || 'short';  // input tokens: short about 90, long about 890, assistant about 2,000 (the real mean is 1,936)
const answerTime = new Trend('answer_s'), outTokens = new Counter('out_tokens'), inTokens = new Counter('in_tokens'), failed = new Rate('failed');

export const options = {
  scenarios: { s: { executor: 'constant-vus', vus: Number(__ENV.VUS), duration: __ENV.SECONDS + 's', gracefulStop: '60s' } },
  summaryTrendStats: ['count', 'med', 'p(95)', 'max'],
};

export default function () {
  const n = { short: 1, long: 24, assistant: 56 }[SIZE];
  const first = Math.floor(Math.random() * RULES.length);  // another text each time, so the model cannot reuse the whole prompt
  const text = Array.from({ length: n }, (_, i) => RULES[(first + i) % RULES.length]).join('\n');
  const r = http.post('http://litellm.ai.svc.cluster.local:4000/v1/chat/completions', JSON.stringify({
    model: 'load-test', temperature: 0, max_tokens: 100,
    messages: [{ role: 'system', content: 'You explain the rules of a fictional trading platform. Use only the given rules. Answer in 3 short sentences.' },
               { role: 'user', content: `RULES:\n${text}\n\nExplain rule number 1 to a new client. /no_think` }],
  }), { headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${__ENV.LLM_API_KEY}` }, timeout: '90s' });
  failed.add(r.status !== 200);
  answerTime.add(r.timings.duration / 1000);  // failures count too: a client waited that long
  if (r.status === 200) { const u = r.json('usage'); outTokens.add(u.completion_tokens); inTokens.add(u.prompt_tokens); }
  else sleep(2);  // never hammer a gateway that already fails
}

export function handleSummary(d) {
  const v = (m, k) => (d.metrics[m] ? d.metrics[m].values[k] : 0);
  const secs = d.state.testRunDurationMs / 1000, n = v('answer_s', 'count');
  return { stdout: JSON.stringify({ size: SIZE, vus: Number(__ENV.VUS), answers: n, failed: +(v('failed', 'rate') * 100).toFixed(1),
    p50_s: +v('answer_s', 'med').toFixed(2), p95_s: +v('answer_s', 'p(95)').toFixed(2), max_s: +v('answer_s', 'max').toFixed(2),
    out_tokens_per_s: +(v('out_tokens', 'count') / secs).toFixed(1), in_tokens_per_answer: Math.round(v('in_tokens', 'count') / n), seconds: Math.round(secs) }) + '\n' };
}
