"""Validate the production environment before anything starts: python -m core.config_check (exit code 1 on error)."""
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit


def problems(env=None):
    env = os.environ if env is None else env
    errors, warnings = [], []
    production = env.get("REGEN_ENV") == "production"
    if not production:
        errors.append("REGEN_ENV must be 'production' for a release.")
    dsn = env.get("DATABASE_URL", "")
    if not dsn.startswith(("postgresql://", "postgresql+psycopg://")):
        errors.append("DATABASE_URL must point to PostgreSQL (SQLite is for isolated tests only).")
    issuer, audience, cert = env.get("REGEN_AUTH_ISSUER", ""), env.get("REGEN_AUTH_AUDIENCE", ""), env.get("REGEN_AUTH_CERT_FILE", "")
    origins = [o.strip() for o in env.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    if urlsplit(issuer).scheme != "https" or not audience or not cert or not Path(cert).is_file():
        errors.append("REGEN_AUTH_ISSUER (https), REGEN_AUTH_AUDIENCE and an existing REGEN_AUTH_CERT_FILE are required.")
    if not origins or any(urlsplit(o).scheme != "https" or "*" in o for o in origins):
        errors.append("ALLOWED_ORIGINS must list explicit https origins.")
    if env.get("REGEN_DEV_IDENTITY") == "1":
        errors.append("REGEN_DEV_IDENTITY must not be set in production.")
    if env.get("REGEN_ALLOW_SIMULATION") == "1":
        warnings.append("REGEN_ALLOW_SIMULATION=1 lets simulated devices exist; keep it off for real facilities.")
    if env.get("REGEN_WORKERS", "continuous") not in ("continuous", "manual"):
        errors.append("REGEN_WORKERS must be 'continuous' or 'manual'.")
    if env.get("REGEN_WORKERS") == "manual":
        warnings.append("REGEN_WORKERS=manual: no continuous monitoring; evaluations, reports and investigations run only when a member requests them.")
    if env.get("REGEN_AI_PROVIDER", "offline") not in ("offline", "ollama", "gemini", "groq", "auto"):
        errors.append("REGEN_AI_PROVIDER is not a recognised value.")
    for name in ("REGEN_DEVICE_REQUESTS_PER_MIN", "REGEN_DEVICE_OBSERVATIONS_PER_MIN", "REGEN_SMTP_PORT"):
        if env.get(name) and not env[name].isdigit():
            errors.append(name + " must be a whole number.")
    for name in ("REGEN_API_WORKERS", "REGEN_DB_POOL_SIZE", "REGEN_DB_MAX_OVERFLOW", "REGEN_USER_REQUESTS_PER_MIN",
                 "REGEN_ANON_REQUESTS_PER_MIN", "REGEN_EXPENSIVE_PER_MIN"):
        if env.get(name) and not (env[name].isdigit() and int(env[name]) >= 1):
            errors.append(name + " must be a whole number of at least 1.")
    if env.get("REGEN_INTEL_CACHE_TTL_S"):
        try:
            if float(env["REGEN_INTEL_CACHE_TTL_S"]) < 0:
                raise ValueError()
        except ValueError:
            errors.append("REGEN_INTEL_CACHE_TTL_S must be a number of seconds, 0 or more.")
    for name in ("REGEN_RATE_LIMIT", "REGEN_DEVICE_IP_RATE_LIMIT"):
        if env.get(name):
            try:
                from limits import parse
                parse(env[name])
            except Exception:
                errors.append(name + " must look like 300/minute.")
    if env.get("REGEN_TRUSTED_PROXIES"):
        import ipaddress
        try:
            for part in env["REGEN_TRUSTED_PROXIES"].split(","):
                network = ipaddress.ip_network(part.strip(), strict=False)
                if network.num_addresses > 256:
                    warnings.append("REGEN_TRUSTED_PROXIES contains a broad network; list only the proxy addresses, since every "
                                    "host in it may state the client address and protocol.")
        except ValueError:
            errors.append("REGEN_TRUSTED_PROXIES must be a comma-separated list of addresses or CIDR networks.")
    if env.get("REGEN_METRICS_TOKEN") and len(env["REGEN_METRICS_TOKEN"]) < 24:
        errors.append("REGEN_METRICS_TOKEN must be at least 24 characters.")
    if env.get("REGEN_SMTP_HOST") and not env.get("REGEN_EMAIL_ALLOWED_DOMAINS"):
        errors.append("Email notifications need REGEN_EMAIL_ALLOWED_DOMAINS; recipients outside it are refused.")
    if not env.get("REGEN_WEBHOOK_ALLOWED_HOSTS"):
        warnings.append("REGEN_WEBHOOK_ALLOWED_HOSTS is empty: any public HTTPS webhook host is accepted.")
    if not env.get("REGEN_WEBHOOK_SIGNING_KEY"):
        warnings.append("REGEN_WEBHOOK_SIGNING_KEY is empty: webhook payloads are not signed.")
    return errors, warnings


def main():
    errors, warnings = problems()
    for line in warnings:
        print("warning:", line)
    for line in errors:
        print("error:", line)
    if errors:
        sys.exit(1)
    print("Configuration accepted.")


if __name__ == "__main__":
    main()
