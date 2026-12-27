# Brief: How a load balancer picks a server (Short)

Data: vidIQ 2026-12-26. Status: **approved by the operator 26 Dec 2026**.
Titles were **not** scored with vidIQ (the remaining 6 credits are kept; renews 1 Jan).

## Angle
One request, three servers: who gets it? Round robin, then why a slow or dead server breaks the naive answer
(least connections, health checks), then L4 vs L7 in one line each. Draws on Ep 01 of the System Design series plan.
Ep 03 (latency and capacity) is the next planned long video and still needs its own research.

## Titles
1. How a Load Balancer Picks a Server
2. What Is a Load Balancer? (in 60 Seconds)
3. Your Server Died. Why Did Nobody Notice?

## Description
What is a load balancer and how does it decide where your request goes? Round robin, least connections,
health checks, and Layer 4 vs Layer 7, in one short walk-through.

## Tags
load balancer,what is a load balancer,how load balancer works,system design,round robin,least connections,health check,layer 4 vs layer 7,nginx,backend engineering

## Thumbnail concept
One arrow hits a box that splits to three servers; the middle server is crossed out in red. Text: "Who gets it?"

## Script outline
1. Hook (0-3 s): "Three servers. One request. Who gets it?"
2. Round robin: take turns. NGINX's default (weighted round robin).
3. Problem: one server is slow. Least connections sends the request to the least busy one.
4. Problem: one server is dead. Health checks take it out of rotation; show the AWS defaults as one example.
5. L4 routes on the connection; L7 reads the request.
6. Close: "The load balancer is why one dead server is not an outage." (needs at least one healthy server left)

## Technical numbers
| Claim | Value | Source (read 2026-12-26) | Checked |
|---|---|---|---|
| NGINX default method | weighted round robin | https://nginx.org/en/docs/http/ngx_http_upstream_module.html | yes |
| NGINX `max_fails` / `fail_timeout` defaults | 1 / 10 s | same page | yes |
| NGINX `least_conn` | fewest active connections, weights counted | same page | yes |
| AWS ALB health check interval (instance, ip) | 30 s | https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html | yes |
| AWS ALB unhealthy / healthy threshold | 2 / 5 | same page | yes |
| AWS ALB layer | 7 | https://docs.aws.amazon.com/elasticloadbalancing/latest/application/introduction.html | yes |
| AWS NLB layer | 4 | https://docs.aws.amazon.com/elasticloadbalancing/latest/network/introduction.html | yes |

Do not say a dead server is removed "instantly": with the ALB defaults above it takes two failed checks, 30 s apart.

## What the research showed
"What is a load balancer" (4,909 searches a month) and "how load balancer works" (3,669) are the askable phrases;
"load balancer" alone is 117,776 with competition 62, India 53%. Small channels broke out with backend explainers
(Skylab, 4.3K subscribers: "3 things about load balancer" 16.1K views, 9.6x). Details: `docs/vidiq/knowledge.md`.
