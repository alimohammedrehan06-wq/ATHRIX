"""Synthetic pattern-classification model for RecallOps (stdlib only).

What this is
------------
A multinomial Naive Bayes classifier (log-space scoring, Laplace/add-one
smoothing) over token unigrams + bigrams + character trigrams and
normalised signal features
(error codes, service-type words). It predicts one of 32 failure-pattern
categories for an incident description, with a temperature-scaled posterior,
top-3 candidates, the features that most support the prediction, and an
out-of-distribution (OOD) rejection when the text looks unlike anything the
model was trained on. A second small Naive Bayes model estimates
temporary-fix risk (low/medium/high) from a proposed fix plus the predicted
pattern; without a proposed fix it falls back to the category prior from the
training labels. Predictions are advisory only and never auto-execute.

Phase 2 (model 2.0.0) widened the taxonomy from 10 to 32 categories and the
synthetic corpus from 1,200 train / 400 eval / 60 OOD to 6,400 / 1,600 / 240,
adding plain-language employee reports, abbreviations/typos, and log-like
signals. Broader coverage is a harder task, so a lower synthetic score than
the old narrow 10-category 98.5% is expected and reported as-is; the point
is honest breadth, not a bigger headline number. This model cannot resolve
ANY problem: a genuinely novel incident should be rejected as OOD, answered
with an honest "no relevant history", and learned from afterwards via
Retain once a human has dealt with it.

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

import functools
import json
import math
import random
import re
from collections import Counter, defaultdict

MODEL_VERSION = "pattern-ml-2.0.0"
DEFAULT_SEED = 20261217
ALPHA = 1.0  # Laplace smoothing
TEMPERATURE = 6.0  # fixed posterior softening; see module caveats
UNKNOWN_RATIO_THRESHOLD = 0.60
# Posterior floor for accepting a prediction. The old 0.30 was set for a
# 10-way taxonomy; with 32 categories the same evidence dilutes across more
# candidates, so the floor is 0.15 (still ~5x the 1/32 uniform rate).
# Below it the top candidate is weak in absolute terms and the honest
# answer is "novel / no relevant pattern history".
MIN_POSTERIOR_THRESHOLD = 0.15
# Bigrams double-count the same phrase as their unigrams, so they carry
# quarter weight; generic metric-unit bigrams otherwise swamp mechanism
# words (root cause of the old dependency_outage confusion).
BIGRAM_WEIGHT = 0.25
# Character trigrams (Phase 2) give misspellings/abbreviated variants some
# shared evidence with the correctly spelled word ("exausted" ~ "exhausted")
# without a spell-checker. Small weight: sub-word evidence is weaker than a
# whole word and must not drown mechanism terms.
CHAR_TRIGRAM_WEIGHT = 0.10
MAX_FEATURE_COUNT = 3  # repetition must not manufacture certainty
# A majority posterior overrides vocabulary novelty in the OOD gate:
# novel wording of a known mechanism is not out-of-distribution.
OOD_CONFIDENCE_OVERRIDE = 0.50
LEAKAGE_THRESHOLD = 0.50

# 32-category taxonomy. The original ten slugs are unchanged (stored
# predictions and tests reference them); Phase 2 added 22. Boundaries that
# matter: auth_token_failure = identity/token invalid, while
# permission_authorization = authenticated but not allowed (role/ACL/tenant)
# and config_secrets_failure = the service's own credentials/settings are
# missing, expired or wrong. cache_stampede = expiry herd rebuilding,
# cache_stale_invalidation = old content served because invalidation did not
# propagate, cdn_edge_failure = the edge network itself. queue_backlog =
# message consumers behind, background_job_scheduler_failure = scheduled
# work missed/duplicated/stuck. dependency_outage = a third-party API is
# down, webhook_delivery_failure = event callbacks failing/duplicating.
# network_dns_tls deliberately stays one category: DNS, routing and
# TLS/certificate failures present alike ("cannot reach / cannot trust the
# peer") and splitting them hurt more than it helped at this data scale.
CATEGORIES = {
    "database_connection_exhaustion": "Database connection exhaustion",
    "dependency_outage": "Dependency / third-party API outage",
    "bad_deploy_config": "Bad deploy or configuration change",
    "cache_stampede": "Cache stampede",
    "queue_backlog": "Queue backlog",
    "auth_token_failure": "Auth / session token failure",
    "disk_resource_exhaustion": "Disk / storage exhaustion",
    "network_dns_tls": "Network, DNS or TLS/certificate failure",
    "memory_leak_oom": "Memory leak / OOM kill",
    "rate_limit_throttling": "Rate-limit throttling",
    "cpu_saturation": "CPU saturation",
    "database_locking_deadlock": "Database locking / deadlock",
    "database_migration_failure": "Database migration failure",
    "database_replication_lag": "Database replication lag",
    "database_slow_query": "Slow database query / missing index",
    "feature_flag_rollout": "Feature-flag rollout mistake",
    "payment_processing_failure": "Payment processing failure",
    "email_notification_delivery": "Email / notification delivery failure",
    "search_index_failure": "Search index failure",
    "file_upload_storage": "File upload / object-storage failure",
    "concurrency_race_condition": "Concurrency / race condition",
    "timezone_clock_skew": "Timezone / clock-skew failure",
    "data_corruption_integrity": "Data corruption / integrity failure",
    "permission_authorization": "Permission / authorization failure",
    "scaling_autoscaling_failure": "Scaling / autoscaling failure",
    "container_orchestration_failure": "Container / orchestration failure",
    "cdn_edge_failure": "CDN / edge delivery failure",
    "websocket_realtime_failure": "WebSocket / realtime failure",
    "background_job_scheduler_failure": "Background job / scheduler failure",
    "config_secrets_failure": "Config / secrets failure",
    "cache_stale_invalidation": "Stale cache / invalidation failure",
    "webhook_delivery_failure": "Webhook delivery failure",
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
    "kubernetes": "runtime", "k8s": "runtime", "pod": "runtime",
    "container": "runtime", "docker": "runtime",
    "elasticsearch": "search_engine", "opensearch": "search_engine",
    "solr": "search_engine", "smtp": "mail_engine", "sendgrid": "mail_engine",
    "stripe": "payment_engine", "paypal": "payment_engine",
    "cloudfront": "cdn_engine", "cloudflare": "cdn_engine",
    "fastly": "cdn_engine", "s3": "object_store", "gcs": "object_store",
    "websocket": "realtime", "websockets": "realtime", "socket": "realtime",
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
    (r"\b409\b|version conflict|optimistic lock", "http_409_conflict"),
    (r"\b413\b|payload too large|entity too large", "http_413_too_large"),
    (r"\b422\b|unprocessable", "http_422"),
    (r"deadlock|lock wait timeout|blocking session|row lock", "db_lock"),
    (r"crashloopbackoff|imagepullbackoff|errimagepull|pod pending|"
     r"unschedulable|node notready|oomkilled", "orchestration"),
    (r"checksum|corrupt|truncated record|integrity check", "corruption"),
    (r"replication lag|replica lag|wal replay|read replica", "replication"),
    (r"seq scan|sequential scan|full table scan|explain plan|n\+1",
     "slow_query"),
    (r"webhook", "webhook"),
    (r"signature verification|hmac", "signature_check"),
    (r"smtp|bounce|dkim|spf|dmarc|spam folder", "mail_delivery"),
    (r"chargeback|declined card|card declined|payment intent|refund",
     "payment"),
    (r"feature flag|flag evaluation|rollout percentage|experiment bucket",
     "feature_flag"),
    (r"cron|scheduled job|job scheduler|missed schedule", "scheduler"),
    (r"daylight saving|dst transition|utc offset|clock skew|ntp",
     "clock_timezone"),
    (r"presigned|multipart upload|object storage|bucket policy",
     "object_upload"),
    (r"index shard|unassigned shard|mapping error|reindex|index lag",
     "search_index"),
    (r"autoscal|hpa|horizontal pod|scale[- ]?up|cold start", "autoscaling"),
    (r"cpu throttl|run queue|load average|cpu saturation", "cpu_pressure"),
    (r"migration|schema version|alter table|backfill", "migration"),
    (r"secret|vault|api key|credential rotation|env var", "secrets"),
    (r"permission denied|access denied|rbac|acl|forbidden for role",
     "permission"),
    (r"stale cache|cache invalidation|purge", "cache_stale"),
    (r"edge cache|cdn|point of presence|origin shield", "cdn_edge"),
    (r"websocket|socket disconnect|reconnect storm|presence", "realtime"),
    (r"race condition|lost update|duplicate submission|double[- ]submit",
     "race"),
]

# Necessary-substring prefilters for the patterns above: a pattern is only
# regex-searched when one of its triggers appears in the text. Every regex
# alternative contains at least one of its triggers, so results are
# identical to searching all patterns; this just keeps feature extraction
# fast at Phase-2 corpus sizes. A test checks equivalence on the corpora.
_SIGNAL_TRIGGERS = {
    "http_429": ('429', 'too many'),
    "http_auth_error": ('401', '403', 'unauthori', 'invalid_token'),
    "http_502": ('502', 'bad gateway'),
    "http_504": ('504', 'gateway time'),
    "http_503": ('503', 'service unavailable'),
    "http_500": ('500', 'internal server'),
    "enospc": ('enospc', 'no space', 'errno 28'),
    "oom_kill": ('oomkilled', 'out of memory', 'exit code 137', 'cgroup'),
    "dns_error": ('eai_again', 'nxdomain', 'name resolution', 'dns'),
    "tls_error": ('x509', 'certificate', 'tls', 'ssl'),
    "db_connection_error": ('sqlstate', 'too_many_connections', 'connection slots'),
    "dead_letter": ('letter',),
    "retry_after": ('retry',),
    "conn_reset": ('econnreset', 'reset'),
    "timeout": ('timed out', 'timeout'),
    "token_error": ('jwt', 'bearer', 'signing', 'audience'),
    "queue_lag": ('consumer lag', 'queue depth', 'backlog'),
    "cache_miss": ('cache miss', 'hot key'),
    "quota": ('quota',),
    "heap": ('heap',),
    "inode": ('inode',),
    "rollback": ('roll',),
    "config": ('config', 'environment variable'),
    "http_409_conflict": ('409', 'version conflict', 'optimistic'),
    "http_413_too_large": ('413', 'too large'),
    "http_422": ('422', 'unprocessable'),
    "db_lock": ('deadlock', 'lock', 'blocking'),
    "orchestration": ('crashloop', 'imagepull', 'errimage', 'pod pending', 'unschedulable', 'notready', 'oomkilled'),
    "corruption": ('checksum', 'corrupt', 'truncated', 'integrity'),
    "replication": ('replica', 'wal'),
    "slow_query": ('scan', 'explain', 'n+1'),
    "webhook": ('webhook',),
    "signature_check": ('signature', 'hmac'),
    "mail_delivery": ('smtp', 'bounce', 'dkim', 'spf', 'dmarc', 'spam'),
    "payment": ('chargeback', 'declined', 'payment intent', 'refund'),
    "feature_flag": ('flag', 'rollout', 'experiment'),
    "scheduler": ('cron', 'schedul'),
    "clock_timezone": ('daylight', 'dst', 'utc', 'clock', 'ntp'),
    "object_upload": ('presigned', 'multipart', 'object storage', 'bucket'),
    "search_index": ('shard', 'mapping', 'reindex', 'index lag'),
    "autoscaling": ('autoscal', 'hpa', 'horizontal', 'scale', 'cold start'),
    "cpu_pressure": ('cpu', 'run queue', 'load average'),
    "migration": ('migration', 'schema', 'alter', 'backfill'),
    "secrets": ('secret', 'vault', 'api key', 'credential', 'env var'),
    "permission": ('permission', 'access denied', 'rbac', 'acl', 'forbidden'),
    "cache_stale": ('stale', 'invalidation', 'purge'),
    "cdn_edge": ('edge', 'cdn', 'presence', 'origin shield'),
    "realtime": ('websocket', 'socket', 'reconnect', 'presence'),
    "race": ('race', 'lost update', 'duplicate', 'double'),
}
_ERROR_REGEXES = [(re.compile(p), name, _SIGNAL_TRIGGERS[name])
                  for p, name in _ERROR_PATTERNS]

_KNOWN_NUMERIC_CODES = {"137", "401", "403", "409", "413", "422", "429",
                        "500", "502", "503", "504"}
_TOKEN_RE = re.compile(r"[a-z]+[0-9]+[a-z]*|[a-z]+|[0-9]+[a-z]+|[0-9]+")


# Small domain synonym map (applied after stemming) so differently worded
# reports of the same mechanism share evidence.
# Keys AND values are post-stem forms (see _stem): e.g. "database" stems to
# "databas", so abbreviations fold to "databas", not "database".
_SYNONYMS = {
    "datastor": "databas", "login": "sign", "unauthoris": "unauthorized",
    "unauthoriz": "unauthorized", "supplier": "vendor",
    "hostnam": "host", "deployment": "deploy", "configuration": "config",
    "build": "releas",
    # Abbreviations employees actually type, folded to the full word so a
    # terse report shares evidence with a formal one.
    "db": "databas", "conn": "connection", "cfg": "config",
    "k8s": "kubernet", "svc": "servic", "msg": "messag",
    "err": "error", "perf": "performanc", "prod": "production",
    "env": "environment", "auth": "authentication",
    "authn": "authentication", "authz": "authorization",
    "mem": "memory", "cpu": "processor",
    "mins": "minut", "hrs": "hour", "secs": "second",
    "pls": "pleas", "cant": "cannot", "wont": "cannot",
    "doesn": "not", "isn": "not", "aren": "not", "didn": "not",
    "hasn": "not", "couldn": "not", "shouldn": "not",
    "pic": "photo", "img": "imag", "pwd": "password",
    "cred": "credential", "acct": "account", "cust": "customer",
    "txn": "transaction", "req": "request", "resp": "respons",
    "perm": "permission",
}


@functools.lru_cache(maxsize=8192)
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
    if tok.endswith("e") and len(tok) >= 4:
        # queue/queued -> queu, cache/cached -> cach, time/timed -> tim:
        # align the bare form with its -ed/-ing variants above.
        tok = tok[:-1]
    return tok


@functools.lru_cache(maxsize=16384)
def _tokenize_cached(text):
    tokens = []
    for tok in _TOKEN_RE.findall(text.lower()):
        if tok.isdigit():
            tok = tok if tok in _KNOWN_NUMERIC_CODES else "num"
        if tok in _STOPWORDS:
            continue
        tok = _stem(tok)
        if tok in _STOPWORDS:  # e.g. notes -> not must not fake negation
            continue
        tokens.append(_SYNONYMS.get(tok, tok))
    return tuple(tokens)


def tokenize(text):
    """Normalised content tokens: lowercase, numbers folded to ``num``
    (well-known status/exit codes kept), stopwords removed, light stemming
    and synonym folding applied."""
    return list(_tokenize_cached(text or ""))


@functools.lru_cache(maxsize=8192)
def _char_trigrams(tok):
    padded = f"#{tok}#"
    return tuple(f"c:{padded[i:i + 3]}" for i in range(len(padded) - 2))


def _signal_features(text):
    lowered = (text or "").lower()
    feats = Counter()
    for regex, name, triggers in _ERROR_REGEXES:
        if any(t in lowered for t in triggers) and regex.search(lowered):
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
    """Unigram + bigram + char-trigram + signal features for one text."""
    tokens = _tokenize_cached(text or "")
    feats = Counter()
    for tok in tokens:
        feats[f"w:{tok}"] += 1
        if len(tok) >= 5 and tok.isalpha():
            for trigram in _char_trigrams(tok):
                feats[trigram] += CHAR_TRIGRAM_WEIGHT
    for first, second in zip(tokens, tokens[1:]):
        feats[f"b:{first}_{second}"] += BIGRAM_WEIGHT
    feats.update(_signal_features(text))
    feats.update(_external_signal_features(signals))
    return Counter({k: v if v <= MAX_FEATURE_COUNT
                    else MAX_FEATURE_COUNT for k, v in feats.items()})


def normalized_token_set(text):
    return set(_tokenize_cached(text or ""))


def jaccard(set_a, set_b):
    if not set_a and not set_b:
        return 1.0
    union = set_a | set_b
    return len(set_a & set_b) / len(union) if union else 0.0


def _max_jaccard(texts_a, texts_b, threshold=LEAKAGE_THRESHOLD):
    """Exact max pairwise Jaccard, computed with bitset parallel counters.

    For each text in A, the intersection size against every text in B is
    counted simultaneously: each token contributes a bitset of the B texts
    containing it, and the bitsets are summed with a bitwise binary counter
    (big-int ops in C). Candidates whose intersection could beat the
    threshold or the best similarity so far are then scored exactly; the
    loop lowers the candidate bar until a size bound proves no unscored
    pair can beat the best found, so the result is exact, not sampled.
    This keeps the all-pairs leakage check affordable at Phase-2 corpus
    sizes (6,400 x 1,600) where a Python inverted-index scan took seconds.
    Empty token sets score 0 here and are caught by the exact-match count.
    """
    sets_a = [normalized_token_set(t) for t in texts_a]
    sets_b = [normalized_token_set(t) for t in texts_b]
    exact = len({tuple(sorted(s)) for s in sets_a} &
                {tuple(sorted(s)) for s in sets_b})
    best, best_pair, above = 0.0, None, 0
    if not sets_a or not sets_b:
        return {"max_jaccard": 0.0, "pairs_above_threshold": 0,
                "exact_token_set_matches": exact, "worst_pair": None}
    token_bits = {}
    for j, tokens in enumerate(sets_b):
        bit = 1 << j
        for tok in tokens:
            token_bits[tok] = token_bits.get(tok, 0) | bit
    sizes_b = [len(s) for s in sets_b]
    min_b = min(sizes_b)
    full_mask = (1 << len(sets_b)) - 1
    # Counter width must hold the largest possible intersection.
    n_bits = max(1, max(len(s) for s in sets_a).bit_length())
    for i, tokens_a in enumerate(sets_a):
        size_a = len(tokens_a)
        if not size_a:
            continue
        counter = [0] * n_bits
        for tok in tokens_a:
            carry = token_bits.get(tok, 0)
            for k in range(n_bits):
                if not carry:
                    break
                counter[k], carry = counter[k] ^ carry, counter[k] & carry
        # Smallest intersection that could exceed the threshold, given the
        # smallest B set; start there and lower the bar only if the size
        # bound cannot yet prove the current best is the true maximum.
        bar = max(1, int(threshold * (size_a + min_b)
                         / (1.0 + threshold)) + 1)
        seen_mask = 0
        while True:
            # Bitmask of B texts whose counter value is >= bar, via bitwise
            # subtraction of the constant bar (borrow-out means count < bar).
            borrow = 0
            for k in range(n_bits):
                const_bit = full_mask if (bar >> k) & 1 else 0
                borrow = (((~counter[k]) & const_bit)
                          | (~(counter[k] ^ const_bit) & borrow)) & full_mask
            candidates = full_mask & ~borrow & ~seen_mask
            seen_mask |= full_mask & ~borrow
            while candidates:
                lowest = candidates & -candidates
                j = lowest.bit_length() - 1
                candidates ^= lowest
                inter = len(tokens_a & sets_b[j])
                union = size_a + sizes_b[j] - inter
                sim = inter / union if union else 0.0
                if sim > threshold:
                    above += 1
                if sim > best:
                    best, best_pair = sim, (i, j)
            if bar <= 1:
                break
            # Unscored pairs share at most bar-1 tokens, so their similarity
            # is at most (bar-1) / (size_a + min_b - (bar-1)).
            bound = (bar - 1) / (size_a + min_b - (bar - 1)) \
                if size_a + min_b - (bar - 1) > 0 else 1.0
            if bound <= best:
                break
            bar -= 1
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
    "pet boarding app", "ferry timetable", "school lunch planner",
    "vet appointment book", "warehouse picking board", "hotel housekeeping",
    "gym class roster", "pharmacy refill desk", "bus pass wallet",
    "allotment watering rota",
]
_EVAL_SERVICES = [
    "bakery ordering board", "dental booking desk", "trail map service",
    "choir rehearsal planner", "bike rental kiosk",
    "garden centre stockroom", "marathon timing system",
    "aquarium visitor app", "coworking room finder",
    "language lesson studio", "optician reminder board",
    "campsite pitch finder", "music exam timetable", "toy library loans",
    "farmers market stall map", "swimming lesson register",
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
    "Ticket from a colleague about {service}: {symptom}. {metric}. "
    "Log line: {error}.",
    "Chat message in the ops channel: {service} — {symptom}. {metric}. "
    "{error}.",
    "Hi team, {service} again: {symptom}. {metric}. Seeing {error}.",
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
    "Handover note on {service}: {symptom}; {metric}. {error}.",
    "Morning standup raised {service} because {symptom}, and {metric}. "
    "{error}.",
]
_TRAIN_CONTEXTS = [
    "Traffic was close to the weekday norm.",
    "No maintenance window was active.",
    "The on-call rota had just changed.",
    "A routine batch finished shortly before.",
    "Customer impact was reported in two regions.",
    "It started sometime after breakfast.",
    "Several staff reported the same thing.",
    "Nothing obvious changed beforehand.",
]
_EVAL_CONTEXTS = [
    "It surfaced during a routine review.",
    "Weekend staffing was in place.",
    "Impact notes mention a single region.",
    "The change calendar looked quiet.",
    "Escalation came from the support desk.",
    "Reports clustered in one office.",
    "The duty manager asked for an update.",
    "It was noticed during morning checks.",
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

# Extra plain-language / abbreviation / typo-flavoured symptoms for the
# original ten categories, merged into their specs below. Train and eval
# lists stay separate; sharing domain vocabulary (db, auth, quota) is
# intended, copying sentences is not.
_AUGMENT_SYMPTOMS = {
    "database_connection_exhaustion": {
        "train": [
            "db conn pool exausted, app waiting forever for a free connection",
            "staff say pages spin and spin; behind it every database connection is taken and none are handed back",
            "connection pool full of idle sessions again, new requests just queue for a session",
            "too many open db connections, the database refuses new ones",
        ],
        "eval": [
            "the database will not accept another connection; the pool is drained by sessions nobody released",
            "colleagues report endless loading while workers wait to borrow a db connection",
        ],
    },
    "dependency_outage": {
        "train": [
            "the outside company we rely on is down, their status page admits a major incident",
            "third-party api stopped responding entirely, our own servers are fine",
            "partner svc returning 502s for everything since midday",
            "everything works until we call the external provider, then it fails",
        ],
        "eval": [
            "an external supplier outage means every integration call comes back with a server error",
            "the vendor platform is unreachable and they confirm the fault is theirs",
        ],
    },
    "bad_deploy_config": {
        "train": [
            "broke right after todays release, was fine yesterday, rolling back fixes it",
            "new version shipped this morning and errors started within minutes",
            "a settings change in the deploy broke request handling for everyone",
            "only the freshly deployed build fails; the old build handled the same traffic",
        ],
        "eval": [
            "the fault arrived with the latest release and disappears when we revert it",
            "since the upgrade went live, valid requests get rejected by the new build",
        ],
    },
    "cache_stampede": {
        "train": [
            "popular cached page expired and thousands of visitors all rebuilt it at once",
            "hot key aged out during peak and identical requests flooded the origin",
            "every worker recomputing the same expired cache entry simultaneously",
            "cache miss storm each time the busy entry lapses",
        ],
        "eval": [
            "when the sought-after cached item expires, duplicate rebuilds swamp the backend",
            "a single hot entry lapsing draws a herd of identical fetches",
        ],
    },
    "queue_backlog": {
        "train": [
            "msgs piling up in the queue, consumers cant keep up, delay now hours",
            "jobs waiting ages because the workers fell behind the incoming rate",
            "backlog growing all afternoon, oldest message is hours old",
            "dead letter pile keeps growing as deliveries fail and retry",
        ],
        "eval": [
            "queued work sits unprocessed for hours while arrivals outpace the consumers",
            "the message backlog deepens and lag keeps widening",
        ],
    },
    "auth_token_failure": {
        "train": [
            "users keep getting logged out, auth token rejected straight after sign in",
            "valid logins bounce back to the sign-in page in a loop",
            "bearer token expired at issue, everyone gets 401s",
            "staff cant stay signed in, session token fails verification",
        ],
        "eval": [
            "people with correct passwords cannot stay signed in; fresh tokens are refused",
            "sign-in succeeds then the next request is unauthorised",
        ],
    },
    "disk_resource_exhaustion": {
        "train": [
            "disk full, writes failing, no space left on the volume",
            "storage ran out of room and saves started failing",
            "log files ate the whole disk again, filesystem at 100 percent",
            "cannot create new files, inodes exhausted on the data volume",
        ],
        "eval": [
            "the volume has no headroom left and persistence errors follow",
            "running out of disk space stopped new records being written",
        ],
    },
    "network_dns_tls": {
        "train": [
            "dns lookups failing, hostnames will not resolve at all",
            "browser says the site certificate expired and blocks the page",
            "tls handshake errors after the cert chain lapsed",
            "name resolution timeouts stop calls reaching internal hosts",
        ],
        "eval": [
            "certificate warnings stop clients connecting; the cert validity period ended",
            "stale dns records route traffic to machines that were retired",
        ],
    },
    "memory_leak_oom": {
        "train": [
            "mem usage creeps up every day until the process gets oom killed",
            "heap keeps growing and never shrinks back, restarts only buy time",
            "workers killed for exceeding memory limit after slow growth",
            "memory leak suspected, footprint doubles over a week",
        ],
        "eval": [
            "the process swells in memory over days and is terminated at its limit",
            "out-of-memory kills follow gradual heap growth",
        ],
    },
    "rate_limit_throttling": {
        "train": [
            "hitting 429s from the partner api, quota used up by midday",
            "too many requests errors whenever traffic bursts",
            "rate limiter shedding our calls, retry-after on every response",
            "api allowance exhausted, told to slow down until the window resets",
        ],
        "eval": [
            "callers reach the request ceiling and get throttled responses",
            "the external quota is spent so further calls are refused",
        ],
    },
}

# Phase-2 categories. Same discipline: separate train/eval phrasing, no seed
# or benchmark story wording, plain-language and log-like variants included.
_NEW_CATEGORY_SPECS = [
    {
        "slug": "cpu_saturation", "risk_weights": (0.35, 0.30, 0.35),
        "train_symptoms": [
            "processor usage pinned near maximum and every request crawls",
            "cpu throttling in the container, run queue lengthening while work waits for cycles",
            "one hot code path burns all processor time and starves everything else",
            "load average several times the core count, pages take ages to respond",
            "staff say the whole system feels like treacle; hosts are processor-bound",
            "a runaway loop pegs a core at full utilisation for hours",
            "cpu saturation after a regex change made matching pathological",
            "noisy neighbour workload steals processor cycles from our service",
            "profiling shows most time in one tight loop, cores fully busy",
            "response times balloon whenever processor usage crosses ninety percent",
        ],
        "eval_symptoms": [
            "cores are saturated and runnable threads queue waiting for processor time",
            "the host is compute-bound; adding memory changed nothing, cycles are the bottleneck",
            "a single busy loop monopolises the processor and latency soars",
            "throttled cpu quota leaves requests crawling despite idle memory and disk",
            "everything slows to a crawl while processor utilisation stays maxed out",
        ],
        "train_metrics": ["processor utilisation at {n} percent sustained",
                          "run queue length reached {n}"],
        "eval_metrics": ["core busy share measured {n} percent",
                         "load average climbed to {n}"],
        "train_errors": ["cpu throttling periods rising in cgroup stats",
                         "watchdog: process consuming {n} percent cpu"],
        "eval_errors": ["saturation alert: processor queue depth {n}",
                        "hot thread spinning in profile samples"],
    },
    {
        "slug": "database_locking_deadlock", "risk_weights": (0.40, 0.25, 0.35),
        "train_symptoms": [
            "two transactions deadlock each other and one is chosen as victim",
            "updates block behind a row lock held by a long open transaction",
            "lock wait timeouts as sessions queue behind one blocking session",
            "writers freeze while a reporting transaction holds locks on hot rows",
            "deadlock detected repeatedly when orders and stock update in opposite order",
            "staff see saves hang; the database shows sessions waiting on locks",
            "an idle-in-transaction session blocks every update to the table",
            "lock contention on the counter row serialises all checkouts",
            "queries that normally take milliseconds wait minutes for a lock",
            "blocking chain traced to one session that never commits",
        ],
        "eval_symptoms": [
            "transactions abort as deadlock victims when they grab rows in opposite order",
            "updates stall behind an uncommitted transaction holding row locks",
            "lock waits pile up and saves time out while reads still work",
            "one blocking session freezes writers across the whole table",
            "contention on a hot row makes concurrent updates queue and fail",
        ],
        "train_metrics": ["lock waiters numbered {n}",
                          "deadlock victims counted {n} per hour"],
        "eval_metrics": ["blocked sessions reached {n}",
                         "longest lock wait stretched to {n} minutes"],
        "train_errors": ["ERROR deadlock detected, transaction aborted",
                         "lock wait timeout exceeded; try restarting transaction"],
        "eval_errors": ["blocking session holds lock for {n} minutes",
                        "serialization failure: could not obtain row lock"],
    },
    {
        "slug": "database_migration_failure", "risk_weights": (0.45, 0.25, 0.30),
        "train_symptoms": [
            "schema migration failed halfway, leaving tables half converted",
            "the backfill script died partway and new columns are only partly filled",
            "app expects the new column but the migration never applied it",
            "adding a not-null constraint failed because old rows contain nulls",
            "migration version mismatch between the application and the database",
            "renaming a column broke the older instances still running during rollout",
            "enum value added in code but the database type rejects it",
            "the data migration duplicated rows when it was restarted",
            "foreign key validation fails on legacy records during the schema change",
            "deploy halted because the migration script errors on production data shapes",
        ],
        "eval_symptoms": [
            "a half-applied schema change left the database between two versions",
            "the backfill stopped midway so migrated fields are inconsistent",
            "code and schema disagree about a column, causing insert failures",
            "constraint validation rejects existing rows and blocks the migration",
            "restarting the data migration created duplicate records",
        ],
        "train_metrics": ["migration step failed at {n} percent complete",
                          "unmigrated rows remaining: {n}"],
        "eval_metrics": ["backfill progress stuck at {n} percent",
                         "schema version behind by {n} steps"],
        "train_errors": ["migration failed: column does not exist",
                         "alter table aborted, constraint violation on existing rows"],
        "eval_errors": ["schema version mismatch detected at startup",
                        "backfill job exited with error after {n} rows"],
    },
    {
        "slug": "database_replication_lag", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "read replica falls minutes behind the primary, users see stale data",
            "a record saved successfully then vanishes when read back from a replica",
            "replication lag grows during bulk writes and reports show old numbers",
            "failover promoted a replica that was missing the latest transactions",
            "read-your-writes broken because reads hit a lagging replica",
            "staff update a profile and the old value keeps showing for minutes",
            "wal replay on the standby cannot keep up with primary write volume",
            "replica lag spikes whenever the nightly import runs",
            "dashboard totals disagree between primary and replica reads",
            "a long transaction on the replica blocks replay of new changes",
        ],
        "eval_symptoms": [
            "the standby trails the primary by minutes so reads return yesterday's values",
            "freshly written rows are missing from replica reads until replay catches up",
            "users see their changes revert briefly because reads go to a lagging copy",
            "replication delay widens under write load and stale reads multiply",
            "promoting the replica lost recent writes it had not yet applied",
        ],
        "train_metrics": ["replication lag at {n} seconds",
                          "replica replay behind by {n} megabytes of wal"],
        "eval_metrics": ["standby delay measured {n} minutes",
                         "stale read reports counted {n} in an hour"],
        "train_errors": ["replication lag threshold breached on replica",
                         "wal receiver disconnected, replay paused"],
        "eval_errors": ["read replica lag alarm: {n} seconds behind primary",
                        "standby replay falling behind write rate"],
    },
    {
        "slug": "database_slow_query", "risk_weights": (0.45, 0.25, 0.30),
        "train_symptoms": [
            "one report query scans the whole table because the index is missing",
            "page loads fire hundreds of tiny queries in an n+1 pattern",
            "explain plan shows a sequential scan over millions of rows",
            "search by email got slower as the users table grew, no index on that column",
            "a join without an index turns a simple lookup into a full scan",
            "staff wait a minute for a list page that queries row by row",
            "query planner chooses a bad plan after statistics went stale",
            "sorting a huge result set in memory because no index provides order",
            "the dashboard query times out scanning years of history rows",
            "adding a filter on an unindexed column made the endpoint crawl",
        ],
        "eval_symptoms": [
            "the endpoint issues a query per row instead of one joined query",
            "lookups degrade as the table grows because the filtered column is unindexed",
            "execution plan reveals a full table scan for a simple search",
            "a stale-statistics plan choice makes the report query crawl",
            "list pages take a minute while hundreds of small queries run",
        ],
        "train_metrics": ["slow query duration reached {n} seconds",
                          "queries per page load counted {n}"],
        "eval_metrics": ["table scan read {n} thousand rows",
                         "endpoint query count peaked at {n}"],
        "train_errors": ["slow query log: seq scan on large table, {n}ms",
                         "explain analyze shows nested loop over unindexed join"],
        "eval_errors": ["query planner chose sequential scan, cost {n}",
                        "n+1 query pattern detected in request trace"],
    },
    {
        "slug": "feature_flag_rollout", "risk_weights": (0.55, 0.20, 0.25),
        "train_symptoms": [
            "the experiment flag exposed the unfinished flow to the wrong audience segment",
            "flag evaluation returns the new variant for users who should be excluded",
            "a stale flag cache keeps serving the old variant after the toggle changed",
            "percentage bucketing puts the same user in both variants across devices",
            "turning the flag on for staff also enabled it for paying customers",
            "the new checkout variant errors only for accounts inside the experiment",
            "flag rules reference a segment that no longer exists, so everyone matches",
            "killing the flag did not take effect because clients cached the evaluation",
            "support sees the beta banner on accounts that never opted in",
            "two flags interact so the combination nobody tested reaches users",
        ],
        "eval_symptoms": [
            "an experiment variant reached users outside its intended segment",
            "toggling the flag off had no effect until cached evaluations expired",
            "bucket assignment flips between visits so users see both variants",
            "only accounts inside the rollout hit the broken new flow",
            "a misconfigured flag rule matched far more people than planned",
        ],
        "train_metrics": ["flag exposure reached {n} percent of accounts",
                          "variant error rate at {n} percent"],
        "eval_metrics": ["experiment audience measured {n} percent",
                         "flag evaluation cache age {n} minutes"],
        "train_errors": ["feature flag evaluation returned unexpected variant",
                         "flag targeting rule matched excluded segment"],
        "eval_errors": ["rollout percentage exceeded configured bucket",
                        "stale flag evaluation served from client cache"],
    },
    {
        "slug": "payment_processing_failure", "risk_weights": (0.35, 0.30, 0.35),
        "train_symptoms": [
            "customers charged twice for a single order at checkout",
            "card payments decline with a generic error even for valid cards",
            "money left the customer's account but the order shows unpaid",
            "refunds stuck in pending for days and never reach customers",
            "the payment page loops on bank authentication and never completes",
            "settlement totals do not match the orders recorded that day",
            "apple pay button fails while card entry works fine",
            "duplicate charge complaints spike after a checkout retry change",
            "payments succeed at the gateway but our records stay in processing",
            "3ds challenge never appears so bank declines the transaction",
        ],
        "eval_symptoms": [
            "shoppers report being billed twice for one purchase",
            "valid cards are refused at the payment step with no clear reason",
            "refund requests sit pending and customers chase support",
            "the bank verification step hangs and checkout cannot finish",
            "gateway took the money yet the order never marked paid",
        ],
        "train_metrics": ["declined payments at {n} percent of attempts",
                          "duplicate charge reports counted {n} today"],
        "eval_metrics": ["payment failure share reached {n} percent",
                         "stuck refunds numbered {n}"],
        "train_errors": ["payment intent requires_action loop detected",
                         "card declined: authentication_required repeated"],
        "eval_errors": ["duplicate charge detected for same basket",
                        "refund pending beyond {n} days"],
    },
    {
        "slug": "email_notification_delivery", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "password reset emails never arrive, nothing in spam either",
            "our mail lands in junk folders since the sending domain changed",
            "bounce rate spikes because the suppression list was wiped",
            "sms messages arrive with garbled characters for some carriers",
            "push notifications stopped reaching android devices after a cert change",
            "dkim signature failing so receiving servers reject our email",
            "template rendering breaks and customers get blank emails",
            "the from address shows a stranger's name in inbox previews",
            "otp texts delayed by the sms aggregator route",
            "unsubscribe link in marketing mail leads to an error page",
        ],
        "eval_symptoms": [
            "account emails vanish; recipients find nothing in inbox or junk",
            "receiving servers reject our messages over failed authentication records",
            "customers receive empty notification emails with missing content",
            "text messages show corrupted characters on certain networks",
            "push alerts silently stopped for one mobile platform",
        ],
        "train_metrics": ["email bounce rate at {n} percent",
                          "undelivered notifications counted {n}"],
        "eval_metrics": ["spam complaint rate reached {n} percent",
                         "failed deliveries numbered {n} per hour"],
        "train_errors": ["smtp 550 rejected: dkim verification failed",
                         "bounce: mailbox unavailable for {n} recipients"],
        "eval_errors": ["mail authentication alignment failure reported",
                        "template render error produced blank message body"],
    },
    {
        "slug": "search_index_failure", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "new products do not appear in search hours after being added",
            "search returns no results for items that definitely exist",
            "index shards unassigned after a node left the cluster",
            "deleted items still show up in search results",
            "a mapping change broke indexing and documents are rejected",
            "search suggestions lag behind catalogue changes by a day",
            "reindex job failed halfway leaving a half-empty index",
            "typo tolerance stopped working so misspellings find nothing",
            "facets counts disagree with the results actually returned",
            "the analyser strips accents so accented names are unfindable",
        ],
        "eval_symptoms": [
            "freshly added listings are missing from search until the next day",
            "removed items keep surfacing in results long after deletion",
            "indexing rejects documents after a field mapping change",
            "cluster health red with unassigned shards and partial results",
            "searching exact titles returns empty while browsing works",
        ],
        "train_metrics": ["index lag at {n} minutes",
                          "rejected documents counted {n} per hour"],
        "eval_metrics": ["unassigned shards numbered {n}",
                         "index freshness behind by {n} hours"],
        "train_errors": ["mapping error: field type conflict on index",
                         "shard allocation failed, cluster status red"],
        "eval_errors": ["document indexing rejected: mapper parsing exception",
                        "search index lag alarm threshold breached"],
    },
    {
        "slug": "file_upload_storage", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "large file uploads fail near the end and restart from zero",
            "presigned upload urls expire before big files finish transferring",
            "profile photos upload but appear as broken images afterwards",
            "multipart upload parts arrive but the completion call errors",
            "virus scanning queue stuck so uploaded documents never become available",
            "uploads over a certain size get a 413 from the proxy",
            "object storage rejects puts with access denied after a policy change",
            "staff cant attach files bigger than a few megabytes",
            "uploaded spreadsheets arrive truncated and will not open",
            "the upload progress bar reaches 100 percent then errors out",
        ],
        "eval_symptoms": [
            "attachments fail partway and users must retry from scratch",
            "big uploads are refused with payload too large errors",
            "files seem to upload yet downloads return corrupted copies",
            "signed upload links lapse during slow connections",
            "documents sit in scanning limbo and never become downloadable",
        ],
        "train_metrics": ["upload failure rate at {n} percent",
                          "average upload size {n} megabytes failing"],
        "eval_metrics": ["failed transfers counted {n} per hour",
                         "scan queue age reached {n} minutes"],
        "train_errors": ["413 payload too large on multipart upload",
                         "presigned url expired during transfer"],
        "eval_errors": ["object storage put denied by bucket policy",
                        "multipart completion failed: part etag mismatch"],
    },
    {
        "slug": "concurrency_race_condition", "risk_weights": (0.40, 0.25, 0.35),
        "train_symptoms": [
            "double-clicking submit creates two identical orders",
            "two editors save at once and one person's changes silently vanish",
            "stock goes negative when simultaneous buyers grab the last item",
            "check-then-act race lets two workers process the same task",
            "balance updates lost when concurrent requests overwrite each other",
            "the same coupon redeemed twice in parallel requests",
            "optimistic locking conflicts spike on the shared document",
            "duplicate records appear when retries race the original request",
            "seat double-booked because both buyers passed the availability check",
            "counter increments lost under parallel load",
        ],
        "eval_symptoms": [
            "simultaneous submissions produce duplicate entries",
            "concurrent edits overwrite each other with no warning",
            "the last item sells twice when buyers check out together",
            "parallel workers both claim the same job and repeat the work",
            "version conflicts reject saves when two people edit together",
        ],
        "train_metrics": ["duplicate submissions counted {n} today",
                          "version conflicts at {n} per hour"],
        "eval_metrics": ["lost update reports numbered {n}",
                         "409 conflicts reached {n} per minute"],
        "train_errors": ["409 version conflict on concurrent update",
                         "duplicate key from racing insert attempts"],
        "eval_errors": ["optimistic lock failure: row modified concurrently",
                        "race detected: same idempotency key processed twice"],
    },
    {
        "slug": "timezone_clock_skew", "risk_weights": (0.45, 0.25, 0.30),
        "train_symptoms": [
            "calendar invites shift by an hour for users in another timezone",
            "audit timestamps appear out of order because server clocks disagree",
            "jobs fire at the wrong local time after the clocks change",
            "token validation fails on one host whose clock drifted minutes ahead",
            "reports split the day at the wrong boundary for overseas offices",
            "expiry times computed in local time break across the dst change",
            "ntp sync lost on a host and its clock wandered",
            "customers see appointment times an hour off from what they booked",
            "log lines from two servers interleave with impossible ordering",
            "a hard-coded utc offset broke when the region changed its rules",
        ],
        "eval_symptoms": [
            "meeting times display an hour wrong after the seasonal clock change",
            "one server's drifting clock makes signed requests look expired",
            "daily totals cut off at the wrong hour for distant timezones",
            "booked times shift when viewed from another region",
            "timestamps from different hosts cannot be ordered reliably",
        ],
        "train_metrics": ["clock skew measured {n} seconds",
                          "offset errors reported by {n} users"],
        "eval_metrics": ["time drift reached {n} minutes",
                         "misaligned reports counted {n}"],
        "train_errors": ["clock skew exceeds tolerance, ntp unsynchronised",
                         "timestamp outside validity window due to drift"],
        "eval_errors": ["dst transition produced ambiguous local times",
                        "utc offset mismatch for stored schedule"],
    },
    {
        "slug": "data_corruption_integrity", "risk_weights": (0.35, 0.30, 0.35),
        "train_symptoms": [
            "customer names show garbled characters after the encoding change",
            "checksum verification fails on stored files, contents altered",
            "records truncated mid-field so addresses lose their endings",
            "totals in the ledger no longer add up after a partial write",
            "images stored last month now open as corrupted files",
            "unicode text turned into mojibake in exported reports",
            "a bit flip in storage silently changed account balances",
            "foreign keys point at records that do not exist",
            "the backup restore produced tables with mismatched row counts",
            "json blobs in the database fail to parse, cut off halfway",
        ],
        "eval_symptoms": [
            "stored documents fail integrity checks and will not open",
            "accented characters render as gibberish across the site",
            "partial writes left records with missing halves",
            "account totals disagree with the underlying entries",
            "restored data contains orphaned references everywhere",
        ],
        "train_metrics": ["checksum failures counted {n}",
                          "corrupt records found: {n}"],
        "eval_metrics": ["integrity check failures reached {n}",
                         "garbled text reports numbered {n}"],
        "train_errors": ["checksum mismatch on stored object",
                         "integrity check failed: truncated record"],
        "eval_errors": ["data corruption detected in table page",
                        "encoding conversion produced invalid sequences"],
    },
    {
        "slug": "permission_authorization", "risk_weights": (0.45, 0.25, 0.30),
        "train_symptoms": [
            "admins suddenly cannot open the settings page, access denied",
            "a role that should edit records gets forbidden errors",
            "users from one organisation can see another organisation's data",
            "new staff accounts lack permissions the team role should grant",
            "the reports section vanished for managers after a role change",
            "api keys with read scope can perform write actions",
            "403 errors for legitimate users on pages they used yesterday",
            "tenant isolation broken, search mixes results across customers",
            "approvers cannot approve because the permission check uses the wrong group",
            "read-only auditors gained delete buttons in the interface",
        ],
        "eval_symptoms": [
            "legitimate managers are locked out of areas their role should allow",
            "one customer's data appears inside another customer's account",
            "forbidden errors block staff doing their normal work",
            "a read-only role can modify records it should only view",
            "permission checks deny the approver group it should accept",
        ],
        "train_metrics": ["403 responses at {n} percent of requests",
                          "access denied reports counted {n}"],
        "eval_metrics": ["forbidden errors reached {n} per hour",
                         "cross-tenant exposure reports: {n}"],
        "train_errors": ["403 forbidden: role lacks required permission",
                         "authorization policy denied access for group"],
        "eval_errors": ["rbac check failed for admin role",
                        "tenant scope missing from query filter"],
    },
    {
        "slug": "scaling_autoscaling_failure", "risk_weights": (0.35, 0.35, 0.30),
        "train_symptoms": [
            "traffic tripled but the autoscaler never added instances",
            "scale-up takes twenty minutes so the morning peak overwhelms us",
            "hitting the maximum replica cap during the sale",
            "cold starts make the first requests after idle time out",
            "the hpa target uses the wrong metric and never triggers",
            "new instances fail health checks and get replaced in a loop",
            "capacity quota in the region prevents launching more servers",
            "scale-down kills instances mid-request every evening",
            "load balancer sends everything to one instance while others idle",
            "the fleet cannot grow because the launch template references a deleted image",
        ],
        "eval_symptoms": [
            "demand surged yet the fleet stayed the same size",
            "autoscaling reacts so slowly the peak is over before help arrives",
            "replica ceiling reached and requests queue despite healthy hosts",
            "first-hit latency after idle periods causes timeouts",
            "scaling metric misconfigured so capacity never follows load",
        ],
        "train_metrics": ["desired replicas {n} but running far fewer",
                          "scale-up delay measured {n} minutes"],
        "eval_metrics": ["instance cap reached at {n} replicas",
                         "cold start latency peaked at {n} seconds"],
        "train_errors": ["autoscaling failed: capacity quota exceeded",
                         "hpa unable to scale, metrics unavailable"],
        "eval_errors": ["scale-up blocked by regional quota",
                        "new instances failing health checks repeatedly"],
    },
    {
        "slug": "container_orchestration_failure", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "pods stuck in crashloopbackoff after the image update",
            "imagepullbackoff because the registry credentials expired",
            "pods pending unschedulable, no node has enough room",
            "a node went notready and its pods were evicted en masse",
            "the deployment rolls out but new pods never become ready",
            "readiness probe failing so traffic never reaches new pods",
            "containers restart repeatedly with exit code 1 and no logs",
            "resource requests too large for any node in the cluster",
            "the ingress points at a service with no endpoints behind it",
            "pod evictions under node pressure during the batch window",
        ],
        "eval_symptoms": [
            "new pods crash on startup in a restart loop",
            "the cluster cannot pull the container image and pods wait",
            "workloads stay pending because nodes lack capacity",
            "health probes keep new instances out of rotation",
            "a failed node evicted everything running on it",
        ],
        "train_metrics": ["restarting pods counted {n}",
                          "pending pods waiting {n} minutes"],
        "eval_metrics": ["unavailable replicas reached {n}",
                         "pod restarts numbered {n} per hour"],
        "train_errors": ["CrashLoopBackOff: back-off restarting failed container",
                         "ImagePullBackOff: failed to pull image"],
        "eval_errors": ["pod unschedulable: insufficient cpu on nodes",
                        "readiness probe failed repeatedly for new pods"],
    },
    {
        "slug": "cdn_edge_failure", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "visitors in one country get errors from the nearest edge location",
            "the cdn serves a stale homepage long after we published the new one",
            "cache purge requests succeed but edge copies remain",
            "images load from origin every time, edge hit ratio collapsed",
            "a tls error only appears through the cdn, direct origin works",
            "geographic routing sends european users to a broken point of presence",
            "the edge returns 502 while the origin is healthy",
            "query strings fragment the edge cache so nothing is reused",
            "old javascript bundle served from edge after deployment",
            "signed url validation at the edge rejects legitimate viewers",
        ],
        "eval_symptoms": [
            "one region sees error pages from the content delivery network",
            "published updates do not appear because edge copies are stale",
            "purges report success yet visitors still get the old page",
            "edge cache hit rate fell off a cliff and origin load surged",
            "direct origin checks pass while the cdn path fails",
        ],
        "train_metrics": ["edge error rate at {n} percent",
                          "cache hit ratio down to {n} percent"],
        "eval_metrics": ["stale edge responses counted {n}",
                         "origin requests multiplied {n}-fold"],
        "train_errors": ["cdn edge returned 502 for origin fetch",
                         "purge completed but stale object still served"],
        "eval_errors": ["point of presence errors in one region",
                        "edge tls handshake failure for viewers"],
    },
    {
        "slug": "websocket_realtime_failure", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "live chat disconnects every few minutes and messages are lost",
            "presence indicators show people online who left hours ago",
            "reconnect storm after a deploy overwhelms the socket servers",
            "real-time updates stop arriving until the page is refreshed",
            "websocket connections drop when users switch wifi networks",
            "typing indicators and live scores freeze mid-match",
            "the load balancer kills idle sockets after sixty seconds",
            "messages arrive out of order in the live feed",
            "half the connected clients stop receiving events silently",
            "socket handshake fails behind the corporate proxy",
        ],
        "eval_symptoms": [
            "the live feed freezes and only a refresh brings new updates",
            "chat sockets drop repeatedly during conversations",
            "online presence is wrong, showing departed users as active",
            "a wave of reconnecting clients swamps the realtime tier",
            "events stop reaching some connected browsers with no error",
        ],
        "train_metrics": ["socket disconnects at {n} per minute",
                          "reconnect attempts peaked at {n} per second"],
        "eval_metrics": ["dropped connections counted {n} per hour",
                         "stale presence records reached {n}"],
        "train_errors": ["websocket close code 1006 abnormal closure spike",
                         "socket handshake rejected by proxy"],
        "eval_errors": ["realtime event delivery lag {n} seconds",
                        "idle connection terminated by load balancer"],
    },
    {
        "slug": "background_job_scheduler_failure", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "the nightly report job simply did not run last night",
            "cron schedule fires twice and invoices are generated in duplicate",
            "a background job has been stuck running for six hours",
            "scheduled emails went out at the wrong time after a schedule edit",
            "jobs scheduled during downtime never catch up",
            "the scheduler leader died and no node took over scheduling",
            "a job that should run hourly runs every minute instead",
            "long-running jobs block the single worker so later jobs miss their slot",
            "the cleanup task silently stopped being scheduled weeks ago",
            "duplicate schedulers after a deploy run every job twice",
        ],
        "eval_symptoms": [
            "a daily scheduled task was skipped with no error anywhere",
            "the same scheduled job executed twice and duplicated its output",
            "background work hangs indefinitely and blocks the schedule",
            "missed jobs during an outage were never replayed",
            "two scheduler instances compete and double-fire tasks",
        ],
        "train_metrics": ["missed schedule count reached {n}",
                          "job runtime stretched to {n} hours"],
        "eval_metrics": ["duplicate job executions counted {n}",
                         "schedule delay measured {n} minutes"],
        "train_errors": ["cron job missed its scheduled window",
                         "scheduler leader election failed, no active scheduler"],
        "eval_errors": ["background job heartbeat stale for {n} minutes",
                        "duplicate scheduler detected running same schedule"],
    },
    {
        "slug": "config_secrets_failure", "risk_weights": (0.45, 0.25, 0.30),
        "train_symptoms": [
            "the service cannot start because a required secret is missing",
            "api key rotated but half the fleet still uses the old credential",
            "vault token expired so the app cannot read its configuration",
            "an environment variable typo points the app at the staging database",
            "the signing secret in production differs between instances",
            "credentials for the storage bucket were revoked without replacement",
            "config file values from the example template shipped to production",
            "the database password changed but the secret store was not updated",
            "feature settings revert because the config service returns defaults",
            "a leaked key was disabled and every integration call now fails auth",
        ],
        "eval_symptoms": [
            "startup fails over a missing environment setting",
            "rotated credentials only reached some instances, causing auth errors",
            "the secret store token lapsed and configuration cannot load",
            "instances disagree on a shared secret so verification fails",
            "a revoked api key broke every outbound integration",
        ],
        "train_metrics": ["instances with stale secrets counted {n}",
                          "config load failures at {n} per minute"],
        "eval_metrics": ["missing setting errors reached {n}",
                         "credential age measured {n} days past rotation"],
        "train_errors": ["missing required environment variable at startup",
                         "vault authentication failed: token expired"],
        "eval_errors": ["secret not found in store for service",
                        "api key revoked, credential rejected"],
    },
    {
        "slug": "cache_stale_invalidation", "risk_weights": (0.45, 0.25, 0.30),
        "train_symptoms": [
            "prices updated in the admin but the shop still shows yesterday's prices",
            "profile changes save yet the old photo keeps appearing",
            "cache invalidation messages are dropped so entries never refresh",
            "deleted announcements still display until the cache expires naturally",
            "one server serves fresh content while another serves stale pages",
            "the invalidation key pattern misses entries with a different prefix",
            "stock levels on the site lag reality because cached values persist",
            "editing a page has no visible effect for hours",
            "stale cache after a bulk import shows products that were removed",
            "negative caching remembers a missing item after it was created",
        ],
        "eval_symptoms": [
            "updated content does not appear; visitors see the previous version",
            "invalidation events are lost so cached entries outlive their data",
            "different servers disagree about the current page content",
            "removed items remain visible until cached copies age out",
            "edits take hours to show because stale entries are served",
        ],
        "train_metrics": ["stale entry age reached {n} hours",
                          "invalidation failures counted {n}"],
        "eval_metrics": ["stale response share at {n} percent",
                         "cache age peaked at {n} minutes"],
        "train_errors": ["cache invalidation message dropped, entry not evicted",
                         "stale cache served beyond ttl"],
        "eval_errors": ["invalidation pattern matched no keys",
                        "negative cache entry blocks new content"],
    },
    {
        "slug": "webhook_delivery_failure", "risk_weights": (0.40, 0.30, 0.30),
        "train_symptoms": [
            "webhook events from the payment provider stopped arriving",
            "our webhook endpoint rejects events over signature verification",
            "the same webhook delivered five times creates duplicate records",
            "partner webhooks time out because our handler does slow work inline",
            "events arrive out of order so status flips backwards",
            "the provider disabled our webhook after repeated 500 responses",
            "webhook payloads changed shape and parsing fails silently",
            "delivery retries exhausted and events are dropped",
            "only some event types arrive, refunds never trigger a callback",
            "the webhook secret mismatch makes every delivery fail validation",
        ],
        "eval_symptoms": [
            "callbacks from the provider no longer reach our endpoint",
            "duplicate webhook deliveries repeat the same side effects",
            "signature checks reject genuine events after a secret change",
            "slow webhook handling causes provider timeouts and retries",
            "missing event notifications leave orders stuck in pending",
        ],
        "train_metrics": ["webhook failure rate at {n} percent",
                          "duplicate deliveries counted {n}"],
        "eval_metrics": ["dropped events reached {n}",
                         "delivery retries peaked at {n} attempts"],
        "train_errors": ["webhook signature verification failed",
                         "webhook endpoint returned 500, retries exhausted"],
        "eval_errors": ["hmac mismatch on incoming webhook",
                        "event delivery disabled after repeated failures"],
    },
]

for _spec in _CATEGORY_SPECS:
    _extra = _AUGMENT_SYMPTOMS.get(_spec["slug"], {})
    _spec["train_symptoms"] = _spec["train_symptoms"] + _extra.get("train", [])
    _spec["eval_symptoms"] = _spec["eval_symptoms"] + _extra.get("eval", [])
_CATEGORY_SPECS = _CATEGORY_SPECS + _NEW_CATEGORY_SPECS
assert {s["slug"] for s in _CATEGORY_SPECS} == set(CATEGORIES), \
    "category specs and taxonomy disagree"
assert len(_CATEGORY_SPECS) == len(CATEGORIES), "duplicate category spec"

# Proposed-fix templates by temporary-fix risk. Train/eval lists separate.
_TRAIN_FIXES = {
    "high": [
        "restart the affected component and monitor",
        "clear the stuck items by hand for now",
        "raise the limit temporarily and move on",
        "retry the failed work manually tonight",
        "flush everything and hope it settles",
        "add a quick workaround without finding the cause",
        "turn it off and on again and see",
        "delete the bad records manually this once",
        "tell users to refresh and try again",
        "bypass the check until someone looks properly",
    ],
    "medium": [
        "add extra capacity while investigating",
        "increase the timeout and watch error rates",
        "expand the resource allocation for headroom",
        "scale out replicas to absorb the load",
        "request a larger quota from the provider",
        "throttle incoming traffic until things calm",
        "fail over to the standby while we dig in",
        "extend the deadline and add a warning alert",
        "route around the affected region for now",
        "increase retries with backoff as a stopgap",
    ],
    "low": [
        "patch the underlying cause and add a regression test",
        "bound the resource with eviction and alert on the trend",
        "fix the faulty code path and verify under load",
        "automate rotation and monitor growth rate",
        "add coalescing plus jitter and test expiry behaviour",
        "correct the configuration and guard it with validation",
        "make the operation idempotent and test concurrent calls",
        "add validation at the boundary and backfill bad data",
        "fix the root cause and add a dashboard alert on the trend",
        "write a migration guard and rehearse the rollback",
    ],
}
_EVAL_FIXES = {
    "high": [
        "bounce the service and see if it clears",
        "manually purge the pile-up this once",
        "bump the ceiling and revisit later",
        "hand-retry the failures before morning",
        "clear the errors by hand and move on",
        "ask users to retry later today",
    ],
    "medium": [
        "provision additional capacity to buy time",
        "lengthen deadlines while the team investigates",
        "shed some load until demand eases",
        "negotiate a higher allowance for the peak",
        "shift traffic to the healthy region meanwhile",
        "widen timeouts while watching the graphs",
    ],
    "low": [
        "repair the root defect and prove it with a load test",
        "cap growth with eviction rules and trend alerts",
        "fix the leak in code and add coverage for the path",
        "validate settings in the pipeline so bad values cannot ship",
        "make retries idempotent and cover the race with tests",
        "fix the cause, backfill affected records, and alert on recurrence",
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
    "The {place} chess club debated an opening gambit over tea.",
    "Potters at the {place} studio glazed bowls for the craft fair.",
    "The {place} running group mapped a new route along the canal.",
    "Historians at the {place} archive catalogued wartime letters.",
    "The {place} bakery iced birthday cakes with lemon buttercream.",
    "Birdwatchers near the {place} spotted herons at dawn.",
    "The {place} drama society rehearsed a comedy about mistaken twins.",
    "Carpenters at the {place} workshop sanded oak table legs.",
    "The {place} astronomy society polished telescope mirrors.",
    "Dancers at the {place} hall practised footwork for the ceilidh.",
    "The {place} allotment society judged the tallest sunflower.",
    "Swimmers at the {place} pool trained for a charity gala.",
    "The {place} bookbinders repaired a torn atlas spine.",
    "Beekeepers near the {place} moved hives away from the footpath.",
    # Novel problems outside the taxonomy: honest OOD, not a pattern match.
    "The office printer near the {place} desk keeps jamming on thick paper.",
    "A courier parcel for the {place} office was left at the wrong building.",
    "The lift in the {place} building shudders between the third and fourth floors.",
    "Meeting room chairs at the {place} office squeak during presentations.",
    "The projector bulb in the {place} training room flickers and dims.",
    "A laptop battery at the {place} desk swelled and lifted the trackpad.",
    "The parking barrier at the {place} site rises halfway then stops.",
    "Catering for the {place} workshop delivered sandwiches without labels.",
    "The phone handset at the {place} reception echoes on speaker mode.",
    "Rain leaked through the {place} office skylight onto a filing cabinet.",
    "The badge reader at the {place} entrance beeps twice for new staff cards.",
    "A delivery bike for the {place} kitchen has a punctured rear tyre.",
]
_OOD_PLACES = ["riverside", "hilltop", "old town", "meadow", "harbour",
               "village", "botanical", "market square", "lakeside",
               "community", "northgate", "elmwood", "stonebridge",
               "fernholt"]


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


def generate_training_corpus(seed=DEFAULT_SEED, per_category=200):
    """Synthetic training examples (template-generated; see module caveats)."""
    return _generate("train", seed, per_category)


def generate_evaluation_corpus(seed=DEFAULT_SEED, per_category=50,
                               ood_count=240):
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
        self._feature_index = None
        self._label_base = None

    def fit(self, labelled_features):
        self._feature_index = None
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

    def _build_index(self):
        """Inverted feature index for fast exact log-score computation.

        log P(feat|label) = log(alpha/denominator_label)
                            + log((count_label(feat)+alpha)/alpha).
        The first term depends only on the label and the total known-feature
        count, so per prediction only labels that actually saw a feature
        need per-feature work. Algebraically identical to the direct
        multinomial NB score; with 32 labels this keeps evaluation of
        1,600 held-out examples fast in pure Python.
        """
        total_docs = sum(self.class_doc_counts.values())
        vocab_size = max(len(self.vocab), 1)
        self._label_base = {}
        for label in self.labels:
            denominator = (self.class_feature_totals[label]
                           + self.alpha * vocab_size)
            self._label_base[label] = (
                math.log(self.class_doc_counts[label] / total_docs),
                math.log(self.alpha / denominator))
        self._feature_index = defaultdict(list)
        for label in self.labels:
            for feat, count in self.feature_counts[label].items():
                if count:
                    self._feature_index[feat].append(
                        (label, math.log((count + self.alpha) / self.alpha)))

    def log_scores(self, feats):
        if getattr(self, "_feature_index", None) is None:
            self._build_index()
        known_total = 0.0
        adjustments = Counter()
        for feat, count in feats.items():
            if feat not in self.vocab:
                continue
            known_total += count
            for label, delta in self._feature_index.get(feat, ()):
                adjustments[label] += count * delta
        return {
            label: prior + known_total * base + adjustments.get(label, 0.0)
            for label, (prior, base) in self._label_base.items()
        }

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
            if feat not in self._nb.vocab or feat.startswith("c:"):
                continue  # char trigrams are evidence, not readable signals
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
            "advisory_only": True,
            "auto_execute": False,
            "advisory": (
                "Text looks unlike the synthetic training patterns; treat "
                "as a novel incident with no relevant pattern history, do "
                "not act on the top candidate, and retain the outcome "
                "afterwards so the system learns it."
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

def train_model(seed=DEFAULT_SEED, per_category=200):
    """Train on the synthetic corpus; metadata carries held-out metrics.

    Deterministic for a given seed: no wall-clock timestamp is recorded
    (``trained_at`` is ``None`` by design).
    """
    corpus = generate_training_corpus(seed=seed, per_category=per_category)
    nb = _MultinomialNB().fit(
        (ex["label"], extract_features(ex["text"])) for ex in corpus)

    fix_feature_cache = {}

    def risk_features(ex):
        # Proposed-fix texts repeat across the corpus; extract once each.
        base = fix_feature_cache.get(ex["proposed_fix"])
        if base is None:
            base = extract_features(ex["proposed_fix"])
            fix_feature_cache[ex["proposed_fix"]] = base
        feats = Counter(base)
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
                     "over unigram+bigram+char-trigram+signal features",
        "categories": sorted(CATEGORIES),
        "category_count": len(CATEGORIES),
        "train_size": len(corpus),
        "train_per_category": per_category,
        "advisory_only": True,
        "auto_execute": False,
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


def evaluate(model=None, seed=DEFAULT_SEED, per_category=50, ood_count=240):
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
    # Top-label calibration bins: does stated confidence match how often
    # the top candidate (accepted or not) is actually right on this
    # synthetic set? Reported, not fitted: temperature stays fixed.
    calibration_bins = [{"count": 0, "confidence_sum": 0.0, "correct": 0}
                        for _ in range(5)]
    for ex in examples:
        result = model.predict(ex["text"], proposed_fix=ex["proposed_fix"])
        support[ex["label"]] += 1
        top = result["top3"][0]
        bin_index = min(int(top["confidence"] * 5), 4)
        calibration_bins[bin_index]["count"] += 1
        calibration_bins[bin_index]["confidence_sum"] += top["confidence"]
        if top["pattern"] == ex["label"]:
            calibration_bins[bin_index]["correct"] += 1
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
        precision = tp / predicted_counts[slug] if predicted_counts[slug] else 0.0
        recall = tp / support[slug] if support[slug] else 0.0
        per_category_metrics[slug] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4)
            if precision + recall else 0.0,
            "support": support[slug],
        }
    weakest = sorted(per_category_metrics.items(),
                     key=lambda kv: (kv[1]["recall"], kv[1]["precision"],
                                     kv[0]))[:5]
    total = len(examples)
    calibration = []
    ece = 0.0
    for index, bucket in enumerate(calibration_bins):
        if not bucket["count"]:
            continue
        mean_confidence = bucket["confidence_sum"] / bucket["count"]
        bin_accuracy = bucket["correct"] / bucket["count"]
        ece += bucket["count"] / total * abs(bin_accuracy - mean_confidence) \
            if total else 0.0
        calibration.append({
            "range": [round(index / 5, 2), round((index + 1) / 5, 2)],
            "count": bucket["count"],
            "mean_confidence": round(mean_confidence, 4),
            "accuracy": round(bin_accuracy, 4),
        })
    ood_rejected = sum(1 for text in ood_texts if model.predict(text)["ood"])
    train_texts = [ex["text"] for ex in generate_training_corpus(
        seed=seed,
        per_category=model.metadata.get("train_per_category", 200))]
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
        "macro_f1": round(sum(s["f1"] for s in per_category_metrics.values())
                          / len(per_category_metrics), 4)
        if per_category_metrics else 0.0,
        "weakest_categories": [
            {"pattern": slug, "recall": stats["recall"],
             "precision": stats["precision"], "f1": stats["f1"]}
            for slug, stats in weakest],
        "calibration": {
            "bins": calibration,
            "expected_calibration_error": round(ece, 4),
            "note": "Top-label confidence vs correctness on this synthetic "
                    "set only; temperature is fixed, not fitted, so treat "
                    "confidence as a ranking signal.",
        },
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
