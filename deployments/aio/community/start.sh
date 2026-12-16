#!/bin/bash -e

print_header(){
    clear
    echo "------------------------------------------------"
    echo "Plane Community (All-In-One)"
    echo "------------------------------------------------"
    echo ""
    echo "You are required to pass below environment variables to the script"
    echo "    DOMAIN_NAME, DATABASE_URL, REDIS_URL, AMQP_URL (or CELERY_BROKER_URL)"
    echo "    AWS_REGION, AWS_ACCESS_KEY_ID"
    echo "    AWS_SECRET_ACCESS_KEY, AWS_S3_BUCKET_NAME"
    echo ""
    echo "Other optional environment variables: "
    echo "    SITE_ADDRESS (default: ':80')"
    echo "    FILE_SIZE_LIMIT (default: 5242880)"
    echo "    APP_PROTOCOL (http or https)"
    echo "    SECRET_KEY (auto-generated on first boot if not set)"
    echo "    LIVE_SERVER_SECRET_KEY (auto-generated on first boot if not set)"
    echo "    CELERY_BROKER_URL (overrides AMQP_URL, e.g. a redis:// URL instead of RabbitMQ)"
    echo "    CELERY_WORKER_POOL (default: threads), CELERY_WORKER_CONCURRENCY (default: 2)"
    echo "    CELERY_EMBED_BEAT (default: true, beat runs inside the worker)"
    echo "    PLANE_SPACE_ENABLED (default: false), PLANE_LIVE_ENABLED (default: true)"
    echo ""
    echo ""
}

check_required_env(){
    echo "Checking required environment variables..."
    local keys=("DOMAIN_NAME" "DATABASE_URL" "REDIS_URL"
                "AWS_REGION" "AWS_ACCESS_KEY_ID" "AWS_SECRET_ACCESS_KEY" "AWS_S3_BUCKET_NAME")
    
    local missing_keys=()
    # Check if the environment variable is set and not empty
    for key in "${keys[@]}"; do
        if [ -z "${!key}" ]; then
            echo "  ❌  '$key' is not set or is empty"
            missing_keys+=("$key")
        fi
    done
    if [ -z "$AMQP_URL" ] && [ -z "$CELERY_BROKER_URL" ]; then
        echo "  ❌  'AMQP_URL' (or 'CELERY_BROKER_URL') is not set or is empty"
        missing_keys+=("AMQP_URL")
    fi

    if [ ${#missing_keys[@]} -gt 0 ]; then
        echo ""
        exit 1
    fi
    # add checkmark
    echo "✅ Required environment variables are available"
    echo ""
}

update_env_value(){
    local key="$1"
    local value="$2"

    # check if the file exists
    if [ ! -f "plane.env" ]; then
        echo "plane.env file not found"
        exit 1
    fi

    # check if the key exists and add it if it doesn't
    if ! grep -q "^$key=.*" plane.env; then
        echo "${key}=${value}" >> plane.env
        return 0
    fi

    # if key and value are not empty, update the value
    if [ -n "$key" ] && [ -n "$value" ]; then
        sed -i "s|^$key=.*|$key=$value|" plane.env
        return 0
    fi

}

check_pre_requisites(){
    check_required_env

    # check if the file exists
    if [ ! -f "plane.env" ]; then
        echo "plane.env file not found"
        exit 1
    fi
    # add a new line to the end of the file
    echo "" >> plane.env
    echo "" >> plane.env
    echo "✅ Pre-requisites checked"
    echo ""
    
}

validate_domain_name() {
    local domain="$1"
    
    # Check if it's an IP address first
    if [[ "$domain" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        echo "IP"
        return 0
    fi
    
    # FQDN validation regex
    local fqdn_regex='^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*\.?$'
    
    if [[ "$domain" =~ $fqdn_regex ]]; then
        # Additional checks
        if [[ ${#domain} -le 253 ]] && [[ ! "$domain" =~ \.\. ]] && [[ ! "$domain" =~ ^- ]] && [[ ! "$domain" =~ -\. ]]; then
            echo "FQDN"
            return 0
        fi
    fi
    
    echo "INVALID"
    return 1
}

update_env_file(){
    echo "Updating environment file..."
    # check if DOMAIN_NAME is valid IP address
    local domain_type=$(validate_domain_name "$DOMAIN_NAME")
    if [ "$domain_type" == "INVALID" ]; then
        echo "DOMAIN_NAME is not a valid FQDN or IP address"
        exit 1
    fi

    local app_protocol=${APP_PROTOCOL:-http}
    
    update_env_value "APP_PROTOCOL" "$app_protocol"
    update_env_value "DOMAIN_NAME" "$DOMAIN_NAME"
    update_env_value "APP_DOMAIN" "$DOMAIN_NAME"
    if [ -n "$SITE_ADDRESS" ]; then
        update_env_value "SITE_ADDRESS" "$SITE_ADDRESS"
    else
        update_env_value "SITE_ADDRESS" ":80"
    fi
    update_env_value "WEB_URL" "$app_protocol://$DOMAIN_NAME"
    update_env_value "CORS_ALLOWED_ORIGINS" "http://$DOMAIN_NAME,https://$DOMAIN_NAME"

    # update database url
    update_env_value "DATABASE_URL" "$DATABASE_URL"
    update_env_value "REDIS_URL" "$REDIS_URL"
    update_env_value "AMQP_URL" "$AMQP_URL"
    
    # update aws credentials
    update_env_value "AWS_REGION" "$AWS_REGION"
    update_env_value "AWS_ACCESS_KEY_ID" "$AWS_ACCESS_KEY_ID"
    update_env_value "AWS_SECRET_ACCESS_KEY" "$AWS_SECRET_ACCESS_KEY"
    update_env_value "AWS_S3_BUCKET_NAME" "$AWS_S3_BUCKET_NAME"
    update_env_value "AWS_S3_ENDPOINT_URL" "${AWS_S3_ENDPOINT_URL:-https://s3.${AWS_REGION}.amazonaws.com}"
    update_env_value "AWS_S3_UPLOAD_METHOD" "${AWS_S3_UPLOAD_METHOD:-POST}"
    update_env_value "BUCKET_NAME" "$AWS_S3_BUCKET_NAME"
    update_env_value "USE_MINIO" "0"

    # Optional environment variables
    # SECRET_KEY: if absent or set to a known placeholder/insecure value, preserve whatever
    # is already stored in plane.env (survives restarts), or generate a fresh random value on
    # first boot. Never write a publicly-known or placeholder value into plane.env.
    local _insecure_sk="60gp0byfz2dvffa45cxl20p1scy9xbpf6d8c5y0geejgkyp1b5"
    local _placeholder_sk="change-this-key-on-deployment"
    if [ -z "$SECRET_KEY" ] || [ "$SECRET_KEY" = "$_insecure_sk" ] || [ "$SECRET_KEY" = "$_placeholder_sk" ]; then
        local _stored_sk
        _stored_sk=$(grep "^SECRET_KEY=" plane.env 2>/dev/null | cut -d'=' -f2-)
        if [ -n "$_stored_sk" ] && [ "$_stored_sk" != "$_insecure_sk" ] && [ "$_stored_sk" != "$_placeholder_sk" ]; then
            SECRET_KEY="$_stored_sk"
        else
            SECRET_KEY=$(tr -dc 'a-zA-Z0-9' < /dev/urandom | head -c50)
        fi
    fi
    update_env_value "SECRET_KEY" "$SECRET_KEY"
    update_env_value "FILE_SIZE_LIMIT" "${FILE_SIZE_LIMIT:-5242880}"
    # LIVE_SERVER_SECRET_KEY: same first-boot generation strategy.
    local _insecure_lssk="htbqvBJAgpm9bzvf3r4urJer0ENReatceh"
    local _placeholder_lssk="change-this-key-on-deployment"
    if [ -z "$LIVE_SERVER_SECRET_KEY" ] || [ "$LIVE_SERVER_SECRET_KEY" = "$_insecure_lssk" ] || [ "$LIVE_SERVER_SECRET_KEY" = "$_placeholder_lssk" ]; then
        local _stored_lssk
        _stored_lssk=$(grep "^LIVE_SERVER_SECRET_KEY=" plane.env 2>/dev/null | cut -d'=' -f2-)
        if [ -n "$_stored_lssk" ] && [ "$_stored_lssk" != "$_insecure_lssk" ] && [ "$_stored_lssk" != "$_placeholder_lssk" ]; then
            LIVE_SERVER_SECRET_KEY="$_stored_lssk"
        else
            LIVE_SERVER_SECRET_KEY=$(tr -dc 'a-zA-Z0-9' < /dev/urandom | head -c50)
        fi
    fi
    update_env_value "LIVE_SERVER_SECRET_KEY" "$LIVE_SERVER_SECRET_KEY"

    update_env_value "API_KEY_RATE_LIMIT" "${API_KEY_RATE_LIMIT:-60/minute}"

    echo "✅ Environment file updated"
    echo ""
}

# Process layout. The defaults fit a small team on a host that bills for memory; each
# value can be overridden from the container environment (plane.env never sets them).
set_process_defaults(){
    # Celery: a single worker process running tasks on threads, with beat as a thread
    # inside it, instead of a prefork parent + children + a separate beat process.
    export CELERY_WORKER_POOL="${CELERY_WORKER_POOL:-threads}"
    export CELERY_WORKER_CONCURRENCY="${CELERY_WORKER_CONCURRENCY:-2}"
    export CELERY_EMBED_BEAT="${CELERY_EMBED_BEAT:-true}"
    # Embedded beat needs the EmbeddedBeat bootstep from this repository's plane/celery.py;
    # a backend without it (upstream images) keeps the separate beat process.
    if ! grep -q "EmbeddedBeat" /app/backend/plane/celery.py 2>/dev/null; then
        export CELERY_EMBED_BEAT=false
    fi
    case "${CELERY_EMBED_BEAT,,}" in
        1|true|yes) export PLANE_BEAT_PROCESS=false ;;
        *) export PLANE_BEAT_PROCESS=true ;;
    esac
    # Space serves published projects and intake forms; enable it once something is published.
    export PLANE_SPACE_ENABLED="${PLANE_SPACE_ENABLED:-false}"
    # Live serves collaborative editing of Pages.
    export PLANE_LIVE_ENABLED="${PLANE_LIVE_ENABLED:-true}"
    # MCP serves Plane to AI agents at /mcp; they sign in with Plane over OAuth.
    export PLANE_MCP_ENABLED="${PLANE_MCP_ENABLED:-true}"
    case "${PLANE_MCP_ENABLED,,}" in
        1|true|yes) configure_mcp ;;
    esac
}

# The MCP server (mcp_server.py) is the API's only OAuth client (/auth/o/); both read these.
configure_mcp(){
    local origin="${WEB_URL%/}"
    export PLANE_OAUTH_PROVIDER_BASE_URL="$origin"
    export PLANE_OAUTH_PROVIDER_CLIENT_ID="${PLANE_OAUTH_PROVIDER_CLIENT_ID:-plane-mcp}"
    # Derived from SECRET_KEY, so it is stable across redeploys: the secret also keys the
    # tokens the MCP server issues to its clients, which would otherwise all stop working.
    if [ -z "$PLANE_OAUTH_PROVIDER_CLIENT_SECRET" ]; then
        PLANE_OAUTH_PROVIDER_CLIENT_SECRET=$(python3 -c 'import hashlib, hmac, os; print(hmac.new(os.environ["SECRET_KEY"].encode(), b"plane-mcp-oauth-client", hashlib.sha256).hexdigest())')
    fi
    export PLANE_OAUTH_PROVIDER_CLIENT_SECRET
    # mcp_server.py serves the OAuth callback here (issuer {origin}/mcp + /auth/callback).
    export PLANE_MCP_OAUTH_REDIRECT_URI="$origin/mcp/auth/callback"
    # Browsers are sent to the public URL; the MCP server calls the API directly.
    export PLANE_BASE_URL="$origin"
    export PLANE_INTERNAL_BASE_URL="http://localhost:3004"
}

main(){
    print_header
    check_pre_requisites
    update_env_file

    # load plane.env as exported variables
    export $(grep -v '^#' plane.env | xargs)
    set_process_defaults

    /usr/local/bin/supervisord -c /etc/supervisor/conf.d/supervisor.conf
}

main "$@"