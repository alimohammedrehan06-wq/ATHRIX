"""Synthetic pattern-classification model for RecallOps (stdlib only).

What this is
------------
A multinomial Naive Bayes classifier (log-space scoring, Laplace/add-one
smoothing) over token unigrams + bigrams and normalised signal features
(error codes, service-type words). It predicts one of ten failure-pattern
categories for an incident description, with a temperature-scaled posterior,
top-3 candidates, the features that most support the prediction, and an
out-of-distribution (OOD) rejection when the text looks unlike anything the
model was trained on. A second small Naive Bayes model estimates
temporary-fix risk (low/medium/high) from a proposed fix plus the predicted
pattern; without a proposed fix it falls back to the category prior from the
training labels.

Honest caveats (these must travel with any quoted number)
----------------------------------------------------------
- ALL training and evaluation data here is SYNTHETIC, generated in this file
  from hand-written templates with slot filling. It is not real incident
  history and says nothing about accuracy on real production incidents.
- Training templates and held-out evaluation templates are separate lists
  with different phrasing, different service names, and different values, and
  neither copies the seed stories (``seed_data.py``) or benchmark cases.
  ``leakage_report`` measures normalised-token Jaccard similarity so that
  claim is checked, not just asserted. Even so, synthetic held-out accuracy
  flatters the model: real incident text is messier and categories overlap.
- A fixed temperature softens Naive Bayes' notoriously overconfident
  posteriors; it is not fitted on real data (a synthetic validation split
  saturates and would pick temperature 1, i.e. false certainty). Treat
  ``confidence`` as a ranking signal, not a probability guarantee.
- Temporary-fix risk labels are synthetic assumptions encoded in the fix
  templates and per-category weights below, not observed fix outcomes.
- No live calls, no third-party packages: pure standard library.

CLI: ``python -m recallops.pattern_ml`` prints training/evaluation metrics
as JSON.
"""

import json
import math
import random
import re
from collections import Counter, defaultdict

MODEL_VERSION = "pattern-ml-1.1.0"
DEFAULT_SEED = 20261217
ALPHA = 1.0  # Laplace smoothing
TEMPERATURE = 6.0  # fixed posterior softening; see module caveats
UNKNOWN_RATIO_THRESHOLD = 0.60
MIN_POSTERIOR_THRESHOLD = 0.30
# Bigrams double-count the same phrase as their unigrams, so they carry
# quarter weight; generic metric-unit bigrams otherwise swamp mechanism
# words (root cause of the old dependency_outage confusion).
BIGRAM_WEIGHT = 0.25
MAX_FEATURE_COUNT = 3  # repetition must not manufacture certainty
# A majority posterior overrides vocabulary novelty in the OOD gate:
# novel wording of a known mechanism is not out-of-distribution.
OOD_CONFIDENCE_OVERRIDE = 0.50
LEAKAGE_THRESHOLD = 0.50

CATEGORIES = {
    "database_connection_exhaustion": "Database connection exhaustion",
    "dependency_outage": "Dependency / upstream outage",
    "bad_deploy_config": "Bad deploy or configuration change",
    "cache_stampede": "Cache stampede",
    "queue_backlog": "Queue backlog",
    "auth_token_failure": "Auth token failure",
    "disk_resource_exhaustion": "Disk / storage exhaustion",
    "network_dns_tls": "Network, DNS or TLS failure",
    "memory_leak_oom": "Memory leak / OOM kill",
    "rate_limit_throttling": "Rate-limit throttling",
}
RISK_LEVELS = ("low", "medium", "high")

# ---------------------------------------------------------------------------
# Feature extraction
# ---------------------------------------------------------------------------

_STOPWORDS = frozenset(
    "a an the and or of to in on for with as at by from is are was were be "
    "been it its this that these those while after before during into over "
    "under again still just so than then when who whom what which our "
    "their we they them us you he she his her plus note notes".split()
)

# Service-type synonyms normalised to one signal feature each, so e.g.
# "gateway" and "api" contribute the same evidence.
_SERVICE_TYPE_MAP = {
    "api": "api", "gateway": "api", "endpoint": "api", "rest": "api",
    "worker": "worker", "consumer": "worker", "job": "worker",
    "pipeline": "pipeline", "ingest": "pipeline", "etl": "pipeline",
    "portal": "web", "frontend": "web", "web": "web", "ui": "web",
    "scheduler": "scheduler", "cron": "scheduler",
    "backend": "service", "service": "service", "platform": "service",
    "hub": "service", "system": "service", "app": "service",
    "postgres": "database_engine", "postgresql": "database_engine",
    "mysql": "database_engine", "mariadb": "database_engine",
    "redis": "cache_engine", "memcached": "cache_engine",
    "kafka": "queue_engine", "rabbitmq": "queue_engine", "sqs": "queue_engine",
    "nginx": "proxy", "envoy": "proxy", "haproxy": "proxy",
    "kubernetes": "runtime", "pod": "runtime", "container": "runtime",
}

# (regex over lowercased text, signal name). Generic error vocabulary only.
_ERROR_PATTERNS = [
    (r"\b429\b|too many requests", "http_429"),
    (r"\b401\b|\b403\b|unauthori[sz]ed|invalid_token", "http_auth_error"),
    (r"\b502\b|bad gateway", "http_502"),
    (r"\b504\b|gateway time-?out", "http_504"),
    (r"\b503\b|service unavailable", "http_503"),
    (r"\b500\b|internal server error", "http_500"),
    (r"enospc|no space left|errno 28", "enospc"),
    (r"oomkilled|out of memory|exit code 137|cgroup limit", "oom_kill"),
    (r"eai_again|nxdomain|name resolution|dns", "dns_error"),
    (r"x509|certificate|tls|ssl handshake", "tls_error"),
    (r"sqlstate|too_many_connections|connection slots", "db_connection_error"),
    (r"dead.?letter", "dead_letter"),
    (r"retry-after|retry after", "retry_after"),
    (r"econnreset|connection reset|reset by peer", "conn_reset"),
    (r"timed out|timeout", "timeout"),
    (r"jwt|bearer|signing key|audience claim", "token_error"),
    (r"consumer lag|queue depth|backlog", "queue_lag"),
    (r"cache miss|hot key", "cache_miss"),
    (r"quota", "quota"),
    (r"heap", "heap"),
    (r"inode", "inode"),
    (r"rollback|rolled back|rolling back", "rollback"),
    (r"config|configuration|environment variable", "config"),
]
_ERROR_REGEXES = [(re.compile(p), name) for p, name in _ERROR_PATTERNS]

_KNOWN_NUMERIC_CODES = {"137", "401", "403", "429", "500", "502", "503", "504"}
_TOKEN_RE = re.compile(r"[a-z]+[0-9]*|[0-9]+")


# Small domain synonym map (applied after stemming) so differently worded
# reports of the same mechanism share evidence.
_SYNONYMS = {
    "datastore": "database", "login": "sign", "unauthoris": "unauthorized",
    "unauthoriz": "unauthorized", "supplier": "vendor",
    "lookups": "lookup", "hostname": "host", "hostnam": "host",
    "deployment": "deploy", "configuration": "config", "build": "release",
}


def _stem(tok):
    """Very light suffix stemming: expires/expired -> expir, retries ->
    retry, throttling/throttled -> throttl. Deliberately crude; it only
    needs to align morphological variants, not be a real stemmer."""
    if len(tok) <= 3 or not tok.isalpha():
        return tok
    if tok.endswith("ies") and len(tok) > 4:
        tok = tok[:-3] + "y"
    elif tok.endswith("ing") and len(tok) > 5:
        tok = tok[:-3]
    elif tok.endswith("ed") and len(tok) > 4:
        tok = tok[:-2]
    elif tok.endswith("es") and len(tok) > 4:
        tok = tok[:-2]
    elif tok.endswith("s") and not tok.endswith("ss"):
        tok = tok[:-1]
    if tok.endswith("e") and len(tok) > 5:
        tok = tok[:-1]
    return tok


def tokenize(text):
    """Normalised content tokens: lowercase, numbers folded to ``num``
    (well-known status/exit codes kept), stopwords removed, light stemming
    and synonym folding applied."""
    tokens = []
    for tok in _TOKEN_RE.findall((text or "").lower()):
        if tok.isdigit():
            tok = tok if tok in _KNOWN_NUMERIC_CODES else "num"
        if tok in _STOPWORDS:
            continue
        tok = _stem(tok)
        if tok in _STOPWORDS:  # e.g. notes -> not must not fake negation
            continue
        tokens.append(_SYNONYMS.get(tok, tok))
    return tokens


def _signal_features(text):
    lowered = (text or "").lower()
    feats = Counter()
    for regex, name in _ERROR_REGEXES:
        if regex.search(lowered):
            feats[f"sig:{name}"] += 1
    for tok in _TOKEN_RE.findall(lowered):
        canonical = _SERVICE_TYPE_MAP.get(tok)
        if canonical:
            feats[f"sig:svc_{canonical}"] += 1
    return feats


def _external_signal_features(signals):
    """Normalise caller-supplied signals (dict, list, or string) to features."""
    feats = Counter()
    if not signals:
        return feats
    if isinstance(signals, dict):
        items = [f"{k}={v}" for k, v in signals.items()]
    elif isinstance(signals, (list, tuple, set)):
        items = [str(s) for s in signals]
    else:
        items = [str(signals)]
    for item in items:
        key = re.sub(r"[^a-z0-9]+", "_", item.lower()).strip("_")
        if key:
            feats[f"sig:ext_{key}"] += 1
        feats.update(_signal_features(item))
        for tok in tokenize(item):
            feats[f"w:{tok}"] += 1
    return feats


def extract_features(text, signals=None):
    """Unigram + bigram + signal feature counts for one incident text."""
    tokens = tokenize(text)
    feats = Counter()
    for tok in tokens:
        feats[f"w:{tok}"] += 1
    for first, second in zip(tokens, tokens[1:]):
        feats[f"b:{first}_{second}"] += BIGRAM_WEIGHT
    feats.update(_signal_features(text))
    feats.update(_external_signal_features(signals))
    return Counter({k: min(v, MAX_FEATURE_COUNT) for k, v in feats.items()})


def normalized_token_set(text):
    return set(tokenize(text))


def jaccard(set_a, set_b):
    if not set_a and not set_b:
        return 1.0
    union = set_a | set_b
    return len(set_a & set_b) / len(union) if union else 0.0


def _max_jaccard(texts_a, texts_b, threshold=LEAKAGE_THRESHOLD):
    """Exact max pairwise Jaccard via an inverted index (pairs sharing no
    token have similarity 0, so only candidate pairs are scored)."""
    sets_a = [normalized_token_set(t) for t in texts_a]
    sets_b = [normalized_token_set(t) for t in texts_b]
    index = defaultdict(list)
    for j, tokens in enumerate(sets_b):
        for tok in tokens:
            index[tok].append(j)
    best, best_pair, above = 0.0, None, 0
    for i, tokens_a in enumerate(sets_a):
        intersections = Counter()
        for tok in tokens_a:
            for j in index.get(tok, ()):
                intersections[j] += 1
        for j, inter in intersections.items():
            union = len(tokens_a) + len(sets_b[j]) - inter
            sim = inter / union if union else 0.0
            if sim > threshold:
                above += 1
            if sim > best:
                best, best_pair = sim, (i, j)
    exact = len({tuple(sorted(s)) for s in sets_a} &
                {tuple(sorted(s)) for s in sets_b})
    return {
        "max_jaccard": round(best, 4),
        "pairs_above_threshold": above,
        "exact_token_set_matches": exact,
        "worst_pair": (
            {"a": texts_a[best_pair[0]][:200], "b": texts_b[best_pair[1]][:200]}
            if best_pair else None
        ),
    }


def leakage_report(train_texts, eval_texts, external_texts=None,
                   threshold=LEAKAGE_THRESHOLD):
    """Near-duplicate / leakage check between corpora.

    Reports the maximum normalised-token Jaccard similarity for train/eval
    and, when ``external_texts`` are supplied (e.g. seed stories and
    benchmark cases), train/external and eval/external. ``passed`` means
    every maximum is at or below ``threshold`` with no exact token-set
    matches. This checks surface overlap only; it cannot prove semantic
    independence, which is why the template lists are also kept separate.
    """
    report = {
        "threshold": threshold,
        "train_size": len(train_texts),
        "eval_size": len(eval_texts),
        "train_eval": _max_jaccard(train_texts, eval_texts, threshold),
    }
    if external_texts:
        report["external_size"] = len(external_texts)
        report["train_external"] = _max_jaccard(
            train_texts, external_texts, threshold)
        report["eval_external"] = _max_jaccard(
            eval_texts, external_texts, threshold)
    checks = [v for k, v in report.items()
              if isinstance(v, dict) and "max_jaccard" in v]
    report["passed"] = all(
        c["max_jaccard"] <= threshold and c["exact_token_set_matches"] == 0
        for c in checks)
    return report


# ---------------------------------------------------------------------------
# Synthetic corpus. Training and evaluation template lists are deliberately
# separate: different frames, symptom phrasing, services, contexts, errors.
# Service names and stories do not reuse seed_data.py / benchmark material.
# ---------------------------------------------------------------------------

_TRAIN_SERVICES = [
    "freight tracker", "clinic portal", "library catalogue", "fleet dispatch",
    "ticketing hub", "course player", "weather ingest",
    "parking meter platform", "museum guide", "farm sensor network",
    "pet boarding app", "ferry timetable",
]
_EVAL_SERVICES = [
    "bakery ordering board", "dental booking desk", "trail map service",
    "choir rehearsal planner", "bike rental kiosk",
    "garden centre stockroom", "marathon timing system",
    "aquarium visitor app", "coworking room finder",
    "language lesson studio",
]
_TRAIN_SERVICE_TYPES = ["api", "worker", "gateway", "pipeline", "portal",
                        "scheduler"]
_EVAL_SERVICE_TYPES = ["backend", "service", "platform", "hub", "frontend",
                       "consumer"]

_TRAIN_FRAMES = [
    "{service} {symptom}. {metric}. Log: {error}.",
    "Alert on {service}: {symptom}. {metric}; {error}.",
    "Operators watching {service} see {symptom}. {metric}. {error}.",
    "Incident opened for {service} after reports that {symptom}. "
    "{metric}. {error}.",
    "{service} degraded — {symptom}. {metric}. Telemetry: {error}.",
    "Support escalations mention {service}: {symptom}. {metric}. {error}.",
]
_EVAL_FRAMES = [
    "Field notes from {service} describe {symptom}, with {metric}. "
    "Observed signal: {error}.",
    "During the review, {service} showed {symptom}; {metric}. "
    "Evidence line: {error}.",
    "Users of {service} hit trouble as {symptom}. {metric}. "
    "Recorded fault: {error}.",
    "A post-incident summary for {service} cites {symptom} plus {metric}. "
    "{error}.",
    "{service} health board flagged {symptom} while {metric}. {error}.",
]
_TRAIN_CONTEXTS = [
    "Traffic was close to the weekday norm.",
    "No maintenance window was active.",
    "The on-call rota had just changed.",
    "A routine batch finished shortly before.",
    "Customer impact was reported in two regions.",
]
_EVAL_CONTEXTS = [
    "It surfaced during a routine review.",
    "Weekend staffing was in place.",
    "Impact notes mention a single region.",
    "The change calendar looked quiet.",
    "Escalation came from the support desk.",
]

# risk_weights: (low, medium, high) synthetic prior over temporary-fix risk.
_CATEGORY_SPECS = [
    {
        "slug": "database_connection_exhaustion", "risk_weights": (0.45, 0.25, 0.30),
        "train_symptoms": [
            "borrowers waiting on the datastore pool while idle handles accumulate",
            "new sessions refused because every pooled connection is checked out",
            "queries stalling at checkout from the connection pool, active work low",
            "pool wait queue lengthening as leaked handles are never returned",
            "application threads blocked acquiring a database session",
            "free connection count pinned at zero despite modest query volume",
        ],
        "eval_symptoms": [
            "workers cannot obtain a datastore handle and sit in the pool wait line",
            "session checkout times balloon while dormant connections hog the pool",
            "the pool reports no available slots for fresh queries",
            "handles borrowed by finished requests are not coming back",
        ],
        "train_metrics": ["pool utilisation at {n} percent",
                          "waiters queued for a session: {n}"],
        "eval_metrics": ["idle handles numbered {n}",
                         "checkout wait p95 reached {n} seconds"],
        "train_errors": ["SQLSTATE 53300 too_many_connections",
                         "pool timeout after {n}ms acquiring connection",
                         "FATAL remaining connection slots are reserved"],
        "eval_errors": ["connection pool exhausted: 0 idle, {n} in use",
                        "timeout expired while waiting for a pooled session"],
    },
    {
        "slug": "dependency_outage", "risk_weights": (0.35, 0.35, 0.30),
        "train_symptoms": [
            "calls to the upstream vendor endpoint failing with gateway errors",
            "third-party service returning server errors on every request",
            "partner platform unreachable while our own hosts stay healthy",
            "external provider status degraded and responses stopped arriving",
            "downstream vendor API timing out across all regions",
            "integration partner rejecting requests with 502 responses",
            "supplier confirms an incident on their side; our hosts and network are healthy",
            "nothing changed locally, yet the outside provider stopped answering",
            "partner status incident declared while internal checks all pass",
            "requests fail only when they leave us for the third-party platform",
        ],
        "eval_symptoms": [
            "the outside supplier endpoint is down and requests fail upstream",
            "vendor-side incident leaves our integration calls unanswered",
            "external service errors spike although local health checks pass",
            "partner gateway keeps returning bad gateway responses",
        ],
        "train_metrics": ["upstream error share at {n} percent",
                          "vendor response time beyond {n} seconds",
                          "upstream failures arriving at {n} a minute",
                          "provider errors counted {n} each minute"],
        "eval_metrics": ["failed supplier calls numbered {n} per minute",
                         "provider success rate down to {n} percent"],
        "train_errors": ["HTTP 502 Bad Gateway from upstream",
                         "upstream connect error or disconnect",
                         "provider status page: major outage"],
        "eval_errors": ["503 service unavailable from vendor endpoint",
                        "vendor incident declared by their support team"],
    },
    {
        "slug": "bad_deploy_config", "risk_weights": (0.55, 0.20, 0.25),
        "train_symptoms": [
            "errors began minutes after the new release rolled out",
            "fresh configuration value broke request handling on deploy",
            "canary build introduced failures that vanish on rollback",
            "settings change shipped today flipped behaviour for all tenants",
            "new version rejects valid payloads since the rollout",
            "feature toggle misconfigured during this morning release",
            "only the newly released build is affected; the previous version was fine",
            "fault appeared with the configuration push and tracks the change window",
            "reverting the shipped settings restores normal behaviour",
            "regression arrived with the version bump, not with traffic",
        ],
        "eval_symptoms": [
            "trouble started right after the latest build reached production",
            "a mistaken config edit in the release broke the service",
            "rolling back the deployment clears the errors immediately",
            "the newly shipped version mishandles requests the old one accepted",
        ],
        "train_metrics": ["error rate jumped to {n} percent post-release",
                          "failures began {n} minutes after rollout",
                          "new-build rejections arriving at {n} a minute",
                          "error onset {n} seconds after the change landed"],
        "eval_metrics": ["defect rate reached {n} percent on the new build",
                         "onset aligned with deployment marker {n}"],
        "train_errors": ["config validation failed: unknown key",
                         "invalid environment variable value at startup",
                         "release build {n} error budget burning"],
        "eval_errors": ["bad configuration detected during boot checks",
                        "deployment marker aligns with error onset"],
    },
    {
        "slug": "cache_stampede", "risk_weights": (0.40, 0.25, 0.35),
        "train_symptoms": [
            "popular cached entry expired and crowds of requests rebuild it together",
            "hot key lapse sends identical lookups flooding the origin",
            "synchronised expiry of many entries triggers a rebuild surge",
            "cache misses spike as one sought-after item is recomputed repeatedly",
            "thundering herd after the shared entry aged out",
            "every worker recomputes the same expired value simultaneously",
        ],
        "eval_symptoms": [
            "when the sought-after entry lapses, duplicate rebuilds overwhelm the backend",
            "a single expired hot item draws a stampede of identical fetches",
            "miss ratio jumps because crowds miss on the same key at once",
            "origin load surges each time the popular entry expires",
        ],
        "train_metrics": ["origin rebuild concurrency reached {n}",
                          "cache miss ratio at {n} percent"],
        "eval_metrics": ["duplicate fetches peaked at {n} per second",
                         "backend queries multiplied {n}-fold at expiry"],
        "train_errors": ["cache miss storm on hot key profile:{n}",
                         "request coalescing absent for expired entry"],
        "eval_errors": ["hot key expired during peak demand",
                        "identical rebuild queries flooding origin"],
    },
    {
        "slug": "queue_backlog", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "message backlog swelling while consumers fall further behind",
            "jobs waiting hours because processing throughput collapsed",
            "dead-letter pile growing as deliveries keep failing",
            "consumer lag climbing and oldest message age rising",
            "work items accumulate faster than workers drain them",
            "retrying deliveries clog the pipeline for newer jobs",
        ],
        "eval_symptoms": [
            "the backlog deepens as consumers cannot keep pace with arrivals",
            "queued tasks sit unprocessed for hours and lag keeps widening",
            "failed deliveries cycle back and block fresher work",
            "oldest queued item age measured in hours",
        ],
        "train_metrics": ["consumer lag at {n} messages",
                          "oldest waiting job aged {n} minutes"],
        "eval_metrics": ["queue depth reached {n} and climbing",
                         "processing delay stretched to {n} hours"],
        "train_errors": ["dead letter queue depth rising steadily",
                         "visibility timeout expiries spiking"],
        "eval_errors": ["consumer lag alarm threshold breached",
                        "redelivery count exceeded {n} attempts"],
    },
    {
        "slug": "auth_token_failure", "risk_weights": (0.50, 0.20, 0.30),
        "train_symptoms": [
            "valid users rejected because access tokens fail verification",
            "sign-in sessions invalidated as signing keys mismatch",
            "bearer credentials expiring immediately after issue",
            "login loop as refreshed tokens are refused by the gateway",
            "identity tokens carry wrong audience and get denied",
            "session cookies accepted but API tokens return unauthorised",
        ],
        "eval_symptoms": [
            "people with correct credentials cannot stay signed in; tokens are rejected",
            "freshly issued access passes fail signature checks",
            "authentication succeeds then the next request is unauthorised",
            "token audience mismatch locks users out",
        ],
        "train_metrics": ["token rejection rate at {n} percent",
                          "failed sign-ins numbered {n} per minute"],
        "eval_metrics": ["unauthorised responses reached {n} percent of calls",
                         "lockout reports counted {n} in an hour"],
        "train_errors": ["401 invalid_token signature verification failed",
                         "JWT audience claim mismatch",
                         "token expired at issue time"],
        "eval_errors": ["403 bearer token rejected by gateway",
                        "signing key id not found in key set"],
    },
    {
        "slug": "disk_resource_exhaustion", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "volume filled up and writes fail for lack of space",
            "storage capacity exhausted by swelling data files",
            "filesystem at full utilisation; new records cannot persist",
            "inode table exhausted though bytes remain free",
            "log archives consumed the remaining disk headroom",
            "write path failing with no-space errors on the data volume",
        ],
        "eval_symptoms": [
            "the data volume has run out of room and saves are failing",
            "storage headroom hit zero after weeks of file growth",
            "cannot create new files because inodes are depleted",
            "disk usage pinned at maximum and persistence errors follow",
        ],
        "train_metrics": ["disk usage at {n} percent of capacity",
                          "free space down to {n} megabytes"],
        "eval_metrics": ["volume utilisation reached {n} percent",
                         "remaining headroom measured {n} megabytes"],
        "train_errors": ["ENOSPC no space left on device",
                         "filesystem {n} percent full on data mount"],
        "eval_errors": ["errno 28 storage exhausted on write",
                        "write failed: volume full"],
    },
    {
        "slug": "network_dns_tls", "risk_weights": (0.45, 0.25, 0.30),
        "train_symptoms": [
            "hostname lookups failing so services cannot resolve peers",
            "TLS handshakes rejected over an expired certificate chain",
            "DNS answers stale and traffic routed to dead addresses",
            "certificate name mismatch breaks encrypted connections",
            "resolver timeouts prevent reaching internal endpoints",
            "intermittent packet loss between availability zones",
            "vendor hostname no longer resolves after their DNS record changed",
            "partner endpoint reachable by address but its certificate name is wrong",
        ],
        "eval_symptoms": [
            "name resolution errors stop calls before they leave the host",
            "browsers distrust the site certificate and block connections",
            "encrypted handshake failures after the certificate lapsed",
            "stale DNS records send clients to retired machines",
        ],
        "train_metrics": ["resolution failures at {n} percent of lookups",
                          "handshake errors numbered {n} per minute"],
        "eval_metrics": ["failed lookups reached {n} per minute",
                         "certificate warnings reported by {n} clients"],
        "train_errors": ["EAI_AGAIN temporary failure in name resolution",
                         "x509 certificate expired for service hostname",
                         "SSL handshake failure alert from peer"],
        "eval_errors": ["NXDOMAIN returned for internal hostname",
                        "certificate verify failed: hostname mismatch"],
    },
    {
        "slug": "memory_leak_oom", "risk_weights": (0.40, 0.25, 0.35),
        "train_symptoms": [
            "resident memory creeping upward day after day until the kernel kills the process",
            "heap keeps growing between collections and never returns to baseline",
            "workers OOM-killed after weeks of steady memory growth",
            "retained objects accumulate and garbage collection pauses lengthen",
            "memory footprint climbs with every processed batch",
            "container memory limit breached repeatedly after slow growth",
        ],
        "eval_symptoms": [
            "the process swells in memory over days and gets killed for exceeding its limit",
            "heap baseline rises steadily; restarts only reset the clock",
            "out-of-memory terminations follow gradual footprint growth",
            "retained data piles up and collection pauses stretch",
        ],
        "train_metrics": ["heap usage at {n} percent and rising",
                          "resident memory grew {n} megabytes daily"],
        "eval_metrics": ["memory footprint up {n} percent this week",
                         "collection pauses stretched to {n} seconds"],
        "train_errors": ["OOMKilled exit code 137 in container runtime",
                         "heap dump shows retained objects dominating"],
        "eval_errors": ["memory cgroup limit exceeded; process terminated",
                        "killed process: out of memory"],
    },
    {
        "slug": "rate_limit_throttling", "risk_weights": (0.35, 0.35, 0.30),
        "train_symptoms": [
            "partner endpoint throttling requests once the quota window fills",
            "too-many-requests responses surge during peak calling",
            "API allowance exhausted and callers are told to slow down",
            "burst traffic trips the limiter and requests are shed",
            "quota consumption outruns the permitted request rate",
            "retry-after headers accompany waves of rejected calls",
        ],
        "eval_symptoms": [
            "callers hit the request ceiling and receive throttling responses",
            "the external quota is spent, so further calls are refused",
            "rate limiter sheds load whenever bursts arrive",
            "too many requests errors dominate at peak volume",
        ],
        "train_metrics": ["throttled share at {n} percent of calls",
                          "quota window consumed in {n} minutes"],
        "eval_metrics": ["rejected calls reached {n} per minute",
                         "allowance remaining fell to {n} requests"],
        "train_errors": ["HTTP 429 too many requests from partner",
                         "Retry-After header set to {n} seconds"],
        "eval_errors": ["429 quota exceeded for this client",
                        "x-ratelimit-remaining header at zero"],
    },
]

# Proposed-fix templates by temporary-fix risk. Train/eval lists separate.
_TRAIN_FIXES = {
    "high": [
        "restart the affected component and monitor",
        "clear the stuck items by hand for now",
        "raise the limit temporarily and move on",
        "retry the failed work manually tonight",
        "flush everything and hope it settles",
        "add a quick workaround without finding the cause",
    ],
    "medium": [
        "add extra capacity while investigating",
        "increase the timeout and watch error rates",
        "expand the resource allocation for headroom",
        "scale out replicas to absorb the load",
        "request a larger quota from the provider",
        "throttle incoming traffic until things calm",
    ],
    "low": [
        "patch the underlying cause and add a regression test",
        "bound the resource with eviction and alert on the trend",
        "fix the faulty code path and verify under load",
        "automate rotation and monitor growth rate",
        "add coalescing plus jitter and test expiry behaviour",
        "correct the configuration and guard it with validation",
    ],
}
_EVAL_FIXES = {
    "high": [
        "bounce the service and see if it clears",
        "manually purge the pile-up this once",
        "bump the ceiling and revisit later",
        "hand-retry the failures before morning",
    ],
    "medium": [
        "provision additional capacity to buy time",
        "lengthen deadlines while the team investigates",
        "shed some load until demand eases",
        "negotiate a higher allowance for the peak",
    ],
    "low": [
        "repair the root defect and prove it with a load test",
        "cap growth with eviction rules and trend alerts",
        "fix the leak in code and add coverage for the path",
        "validate settings in the pipeline so bad values cannot ship",
    ],
}

# Novel out-of-distribution examples: unrelated everyday domains, a few with
# superficially similar words (queue, token, cache) used in other senses.
_OOD_TEMPLATES = [
    "The {place} book club discussed a novel about sailing and shared lemon cake.",
    "Gardeners at the {place} pruned the roses before the spring flower show.",
    "Visitors queued at the {place} bakery counter for sourdough loaves.",
    "She kept a cache of sunflower seeds in the {place} garden shed.",
    "The token for the board game was lost under the sofa at the {place}.",
    "Cooks at the {place} simmered tomato soup with basil and garlic bread.",
    "The {place} football team practised penalty kicks after school.",
    "Astronomers at the {place} photographed a comet through thin cloud.",
    "Children at the {place} painted clay pots for the village fair.",
    "The {place} choir rehearsed harmonies for the winter concert.",
    "Farmers near the {place} harvested wheat before the rain arrived.",
    "A plumber fixed the leaking tap in the {place} kitchen sink.",
    "Hikers leaving the {place} followed the ridge path to the lake.",
    "The {place} library hosted a storytelling morning for toddlers.",
    "Beekeepers at the {place} inspected hives and collected honey frames.",
    "The {place} orchestra tuned violins before the evening recital.",
    "Cyclists gathered at the {place} cafe before the coastal ride.",
    "Teachers at the {place} school planned a science fair about volcanoes.",
    "The {place} market sold peaches, cheese, and handmade soap.",
    "Sailors at the {place} harbour mended nets beside the fishing boats.",
]
_OOD_PLACES = ["riverside", "hilltop", "old town", "meadow", "harbour",
               "village", "botanical", "market square", "lakeside",
               "community"]


def _fill(template, rng):
    return template.replace("{n}", str(rng.choice(
        [3, 7, 12, 25, 40, 60, 85, 95, 120, 300, 900, 4000])))


def _generate(split, seed, per_category, exclude_texts=frozenset()):
    """Generate synthetic examples for split='train' or 'eval'."""
    rng = random.Random(seed)
    if split == "train":
        frames, contexts = _TRAIN_FRAMES, _TRAIN_CONTEXTS
        services, types, fixes = _TRAIN_SERVICES, _TRAIN_SERVICE_TYPES, _TRAIN_FIXES
    else:
        frames, contexts = _EVAL_FRAMES, _EVAL_CONTEXTS
        services, types, fixes = _EVAL_SERVICES, _EVAL_SERVICE_TYPES, _EVAL_FIXES
    examples, seen = [], set(exclude_texts)
    for spec in _CATEGORY_SPECS:
        made, attempts = 0, 0
        while made < per_category and attempts < per_category * 50:
            attempts += 1
            service = f"{rng.choice(services)} {rng.choice(types)}"
            text = rng.choice(frames).format(
                service=service,
                symptom=rng.choice(spec[f"{split}_symptoms"]),
                metric=_fill(rng.choice(spec[f"{split}_metrics"]), rng),
                error=_fill(rng.choice(spec[f"{split}_errors"]), rng),
            )
            if rng.random() < 0.7:
                text += " " + rng.choice(contexts)
            if text in seen:
                continue
            seen.add(text)
            risk = rng.choices(RISK_LEVELS, weights=spec["risk_weights"])[0]
            examples.append({
                "text": text, "label": spec["slug"],
                "proposed_fix": rng.choice(fixes[risk]),
                "temporary_fix_risk": risk, "split": split,
            })
            made += 1
    rng.shuffle(examples)
    return examples


def generate_training_corpus(seed=DEFAULT_SEED, per_category=120):
    """Synthetic training examples (template-generated; see module caveats)."""
    return _generate("train", seed, per_category)


def generate_evaluation_corpus(seed=DEFAULT_SEED, per_category=40,
                               ood_count=60):
    """Held-out synthetic examples from separate templates + novel OOD texts.

    Returns ``{"examples": [...], "ood_texts": [...]}``.
    """
    examples = _generate("eval", seed + 7919, per_category)
    rng = random.Random(seed + 104729)
    ood, seen = [], set()
    attempts = 0
    while len(ood) < ood_count and attempts < ood_count * 50:
        attempts += 1
        text = rng.choice(_OOD_TEMPLATES).format(place=rng.choice(_OOD_PLACES))
        if text not in seen:
            seen.add(text)
            ood.append(text)
    return {"examples": examples, "ood_texts": ood}


# ---------------------------------------------------------------------------
# Multinomial Naive Bayes (log-space, Laplace smoothing)
# ---------------------------------------------------------------------------

class _MultinomialNB:
    def __init__(self, alpha=ALPHA):
        self.alpha = alpha
        self.class_doc_counts = Counter()
        self.feature_counts = defaultdict(Counter)  # label -> feature -> n
        self.class_feature_totals = Counter()
        self.vocab = set()

    def fit(self, labelled_features):
        for label, feats in labelled_features:
            self.class_doc_counts[label] += 1
            for feat, count in feats.items():
                self.feature_counts[label][feat] += count
                self.class_feature_totals[label] += count
                self.vocab.add(feat)
        return self

    @property
    def labels(self):
        return sorted(self.class_doc_counts)

    def log_scores(self, feats):
        total_docs = sum(self.class_doc_counts.values())
        vocab_size = max(len(self.vocab), 1)
        scores = {}
        for label in self.labels:
            score = math.log(self.class_doc_counts[label] / total_docs)
            denominator = (self.class_feature_totals[label]
                           + self.alpha * vocab_size)
            counts = self.feature_counts[label]
            for feat, count in feats.items():
                if feat in self.vocab:
                    score += count * math.log(
                        (counts.get(feat, 0) + self.alpha) / denominator)
            scores[label] = score
        return scores

    def feature_log_prob(self, label, feat):
        denominator = (self.class_feature_totals[label]
                       + self.alpha * max(len(self.vocab), 1))
        return math.log((self.feature_counts[label].get(feat, 0) + self.alpha)
                        / denominator)

    def to_dict(self):
        return {
            "alpha": self.alpha,
            "class_doc_counts": dict(self.class_doc_counts),
            "class_feature_totals": dict(self.class_feature_totals),
            "feature_counts": {label: dict(counts) for label, counts
                               in self.feature_counts.items()},
            "vocab": sorted(self.vocab),
        }

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("model artifact must be an object")
        alpha = data.get("alpha")
        if not isinstance(alpha, (int, float)) or isinstance(alpha, bool) \
                or not (0 < alpha <= 10):
            raise ValueError("model artifact alpha out of range")
        for key in ("class_doc_counts", "class_feature_totals",
                    "feature_counts", "vocab"):
            if key not in data:
                raise ValueError(f"model artifact missing {key}")
        if not data["class_doc_counts"] or not data["vocab"]:
            raise ValueError("model artifact is empty")
        for counts in [data["class_doc_counts"],
                       data["class_feature_totals"],
                       *data["feature_counts"].values()]:
            if any(not isinstance(v, (int, float)) or v < 0
                   for v in counts.values()):
                raise ValueError("model artifact has invalid counts")
        model = cls(alpha=alpha)
        model.class_doc_counts = Counter(data["class_doc_counts"])
        model.class_feature_totals = Counter(data["class_feature_totals"])
        model.feature_counts = defaultdict(
            Counter, {label: Counter(counts) for label, counts
                      in data["feature_counts"].items()})
        model.vocab = set(data["vocab"])
        return model


def _softmax(log_scores, temperature=1.0):
    scaled = {k: v / temperature for k, v in log_scores.items()}
    peak = max(scaled.values())
    exps = {k: math.exp(v - peak) for k, v in scaled.items()}
    total = sum(exps.values())
    return {k: v / total for k, v in exps.items()}


def _humanise_feature(feat):
    if feat.startswith("sig:"):
        return feat[4:].replace("_", " ")
    if feat.startswith(("w:", "b:")):
        return feat[2:].replace("_", " ")
    return feat.replace("_", " ")


class PatternModel:
    """Trained pattern classifier + temporary-fix risk model."""

    def __init__(self, nb, risk_nb, temperature, metadata,
                 category_risk_priors, overall_risk_prior):
        self._nb = nb
        self._risk_nb = risk_nb
        self.temperature = temperature
        self.metadata = metadata
        self._category_risk_priors = category_risk_priors
        self._overall_risk_prior = overall_risk_prior
        self._known_unigrams = None

    # -- prediction ---------------------------------------------------------
    def predict(self, text, signals=None, proposed_fix=None):
        """Predict the failure pattern for an incident description.

        Returns a dict with ``pattern`` (slug, or ``None`` when rejected as
        out-of-distribution), ``label``, ``confidence`` (temperature-scaled
        posterior of the top candidate), ``top3``, ``supporting_signals``,
        ``ood``, ``temporary_fix_risk`` and an ``advisory`` string.
        """
        if not isinstance(text, str):
            raise TypeError("text must be a string")
        tokens = tokenize(text)
        feats = extract_features(text, signals)
        if self._known_unigrams is None:
            self._known_unigrams = {f[2:] for f in self._nb.vocab
                                    if f.startswith("w:")}
        unique = set(tokens)
        unknown_ratio = (
            len([t for t in unique
                 if t not in self._known_unigrams
                 and t not in _KNOWN_NUMERIC_CODES]) / len(unique)
            if unique else 1.0)
        posterior = _softmax(self._nb.log_scores(feats), self.temperature)
        ranked = sorted(posterior.items(), key=lambda kv: -kv[1])
        top_label, top_prob = ranked[0]
        # Combined gate: vocabulary novelty alone does not reject a
        # majority-posterior mechanism match; weak posterior always does.
        ood = (not tokens or top_prob < MIN_POSTERIOR_THRESHOLD
               or (unknown_ratio > UNKNOWN_RATIO_THRESHOLD
                   and top_prob < OOD_CONFIDENCE_OVERRIDE))
        runner_up = ranked[1][0] if len(ranked) > 1 else top_label
        contributions = []
        for feat, count in feats.items():
            if feat not in self._nb.vocab:
                continue
            delta = (self._nb.feature_log_prob(top_label, feat)
                     - self._nb.feature_log_prob(runner_up, feat))
            if delta > 0:
                contributions.append((count * delta, feat))
        generic = {"error", "every", "all", "num", "percent", "per minute"}
        supporting = [x for x in dict.fromkeys(
            _humanise_feature(f) for _, f in
            sorted(contributions, reverse=True)) if x not in generic][:5]
        pattern = None if ood else top_label
        return {
            "pattern": pattern,
            "label": ("Unknown (out of distribution)" if ood
                      else CATEGORIES[top_label]),
            "confidence": round(min(top_prob, 0.99), 4),
            "top3": [{"pattern": label, "label": CATEGORIES[label],
                      "confidence": round(min(prob, 0.99), 4)}
                     for label, prob in ranked[:3]],
            "supporting_signals": supporting,
            "ood": ood,
            "unknown_token_ratio": round(unknown_ratio, 4),
            "temporary_fix_risk": self._predict_risk(pattern, proposed_fix),
            "advisory": (
                "Text looks unlike the synthetic training patterns; treat as "
                "a novel incident and do not act on the top candidate."
                if ood else
                "Synthetic-model suggestion only; confirm against live "
                "evidence and incident history before acting."),
        }

    def _predict_risk(self, pattern, proposed_fix):
        if proposed_fix:
            feats = extract_features(proposed_fix)
            feats[f"pattern={pattern or 'unknown'}"] += 1
            posterior = _softmax(self._risk_nb.log_scores(feats),
                                 temperature=3.0)
            basis = "proposed_fix_model"
        else:
            posterior = dict(self._category_risk_priors.get(
                pattern, self._overall_risk_prior))
            basis = "category_prior"
        distribution = {level: round(min(posterior.get(level, 0.0), 0.99), 4)
                        for level in RISK_LEVELS}
        level = max(distribution, key=distribution.get)
        tied = [k for k, v in distribution.items()
                if v == distribution[level]]
        return {"level": level, "probability": distribution[level],
                "distribution": distribution, "basis": basis,
                "uncertain": len(tied) > 1,
                "basis_label": ("category prior only — no proposed fix was "
                                "assessed" if basis == "category_prior"
                                else "proposed-fix model")}

    # -- serialisation --------------------------------------------------------
    def to_dict(self):
        """JSON-serialisable dict suitable for DB persistence."""
        return {
            "version": MODEL_VERSION,
            "temperature": self.temperature,
            "metadata": self.metadata,
            "nb": self._nb.to_dict(),
            "risk_nb": self._risk_nb.to_dict(),
            "category_risk_priors": self._category_risk_priors,
            "overall_risk_prior": self._overall_risk_prior,
        }

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or data.get("version") != MODEL_VERSION:
            raise ValueError("unsupported pattern model version")
        temp = data.get("temperature")
        if not isinstance(temp, (int, float)) or isinstance(temp, bool) \
                or not (0.1 <= temp <= 100):
            raise ValueError("model artifact temperature out of range")
        nb = _MultinomialNB.from_dict(data["nb"])
        unknown = set(nb.labels) - set(CATEGORIES)
        if unknown:
            raise ValueError(f"model artifact has unknown labels {unknown}")
        return cls(
            nb=nb,
            risk_nb=_MultinomialNB.from_dict(data["risk_nb"]),
            temperature=data["temperature"],
            metadata=data["metadata"],
            category_risk_priors=data["category_risk_priors"],
            overall_risk_prior=data["overall_risk_prior"],
        )


# ---------------------------------------------------------------------------
# Training / evaluation
# ---------------------------------------------------------------------------

def train_model(seed=DEFAULT_SEED, per_category=120):
    """Train on the synthetic corpus; metadata carries held-out metrics.

    Deterministic for a given seed: no wall-clock timestamp is recorded
    (``trained_at`` is ``None`` by design).
    """
    corpus = generate_training_corpus(seed=seed, per_category=per_category)
    nb = _MultinomialNB().fit(
        (ex["label"], extract_features(ex["text"])) for ex in corpus)

    def risk_features(ex):
        feats = extract_features(ex["proposed_fix"])
        feats[f"pattern={ex['label']}"] += 1
        return feats

    risk_nb = _MultinomialNB().fit(
        (ex["temporary_fix_risk"], risk_features(ex)) for ex in corpus)
    risk_counts = defaultdict(Counter)
    overall = Counter()
    for ex in corpus:
        risk_counts[ex["label"]][ex["temporary_fix_risk"]] += 1
        overall[ex["temporary_fix_risk"]] += 1
    category_priors = {
        label: {level: counts[level] / sum(counts.values())
                for level in RISK_LEVELS}
        for label, counts in risk_counts.items()}
    overall_prior = {level: overall[level] / sum(overall.values())
                     for level in RISK_LEVELS}
    metadata = {
        "version": MODEL_VERSION,
        "trained_at": None,  # deterministic synthetic training; no wall clock
        "seed": seed,
        "algorithm": "multinomial naive bayes (log-space, Laplace alpha=1) "
                     "over unigram+bigram+signal features",
        "categories": sorted(CATEGORIES),
        "train_size": len(corpus),
        "train_per_category": per_category,
        "vocab_size": len(nb.vocab),
        "temperature": TEMPERATURE,
        "data": "synthetic template-generated corpus (see module docstring); "
                "not real incident history",
        "metrics": None,
    }
    model = PatternModel(nb, risk_nb, TEMPERATURE, metadata,
                         category_priors, overall_prior)
    metadata["metrics"] = evaluate(model, seed=seed)
    return model


def evaluate(model=None, seed=DEFAULT_SEED, per_category=40, ood_count=60):
    """Held-out synthetic evaluation: accuracy, top-3, per-category
    precision/recall, confusion pairs, OOD rejection, risk accuracy, and
    train/eval leakage. Numbers describe this synthetic set only."""
    if model is None:
        model = train_model(seed=seed)
    seed = (model.metadata or {}).get("seed", seed)
    held_out = generate_evaluation_corpus(
        seed=seed, per_category=per_category, ood_count=ood_count)
    examples, ood_texts = held_out["examples"], held_out["ood_texts"]
    correct = top3_correct = top3_accepted = accepted = risk_correct = 0
    predicted_counts, support, true_positives = Counter(), Counter(), Counter()
    confusions = Counter()
    for ex in examples:
        result = model.predict(ex["text"], proposed_fix=ex["proposed_fix"])
        support[ex["label"]] += 1
        if result["pattern"] == ex["label"]:
            correct += 1
            true_positives[ex["label"]] += 1
        elif result["pattern"] is not None:
            confusions[(ex["label"], result["pattern"])] += 1
        else:
            confusions[(ex["label"], "rejected_ood")] += 1
        if result["pattern"] is not None:
            predicted_counts[result["pattern"]] += 1
        if ex["label"] in [c["pattern"] for c in result["top3"]]:
            top3_correct += 1
            if result["pattern"] is not None:
                top3_accepted += 1
        if result["pattern"] is not None:
            accepted += 1
        if result["temporary_fix_risk"]["level"] == ex["temporary_fix_risk"]:
            risk_correct += 1
    per_category_metrics = {}
    for slug in sorted(CATEGORIES):
        tp = true_positives[slug]
        per_category_metrics[slug] = {
            "precision": round(tp / predicted_counts[slug], 4)
            if predicted_counts[slug] else 0.0,
            "recall": round(tp / support[slug], 4) if support[slug] else 0.0,
            "support": support[slug],
        }
    ood_rejected = sum(1 for text in ood_texts if model.predict(text)["ood"])
    train_texts = [ex["text"] for ex in generate_training_corpus(
        seed=seed,
        per_category=model.metadata.get("train_per_category", 120))]
    total = len(examples)
    return {
        "accuracy": round(correct / total, 4) if total else 0.0,
        "top3_accuracy": round(top3_correct / total, 4) if total else 0.0,
        "top3_accuracy_accepted": (round(top3_accepted / accepted, 4)
                                   if accepted else 0.0),
        "accepted": accepted,
        "rejected": total - accepted,
        "correct": correct,
        "total": total,
        "per_category": per_category_metrics,
        "confusion_pairs": [
            {"expected": expected, "predicted": predicted, "count": count}
            for (expected, predicted), count in confusions.most_common()],
        "ood": {
            "total": len(ood_texts),
            "rejected": ood_rejected,
            "rejection_rate": round(ood_rejected / len(ood_texts), 4)
            if ood_texts else 0.0,
        },
        "temporary_fix_risk": {
            "accuracy": round(risk_correct / total, 4) if total else 0.0,
            "total": total,
        },
        "leakage": leakage_report(train_texts, [ex["text"] for ex in examples]),
        "caveat": "Synthetic held-out set from separate templates; not a "
                  "measure of real-world incident accuracy.",
    }


_DEFAULT_MODEL = None


def predict(text, signals=None, proposed_fix=None, model=None):
    """Module-level convenience wrapper around ``PatternModel.predict``."""
    global _DEFAULT_MODEL
    if model is None:
        if _DEFAULT_MODEL is None:
            _DEFAULT_MODEL = train_model()
        model = _DEFAULT_MODEL
    return model.predict(text, signals=signals, proposed_fix=proposed_fix)


def main():
    model = train_model()
    print(json.dumps({
        "metadata": {k: v for k, v in model.metadata.items()
                     if k != "metrics"},
        "evaluation": model.metadata["metrics"],
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
