#!/usr/bin/env bash
set -e

# SIDDHI VERSION - DEFAULTS TO 5.1.0
SIDDHI_VERSION="${SIDDHI_VERSION:-5.1.0}"

# SIDDHI DOWNLOAD URLS
SIDDHISDK_URL="https://github.com/siddhi-io/siddhi-sdk/releases/download/v${SIDDHI_VERSION}/siddhi-sdk-${SIDDHI_VERSION}.zip"
PYPROXY_URL="https://github.com/siddhi-io/PySiddhi/releases/download/v${SIDDHI_VERSION}/siddhi-python-api-proxy-${SIDDHI_VERSION}.jar"

# Absolute path to this script.
SCRIPT=$(readlink -f $0)
# Absolute path this script is in.
SCRIPTPATH=`dirname $SCRIPT`

# Early fail-fast on missing tools avoids partial state.
for cmd in wget unzip python java time strace; do
    command -v "$cmd" &>/dev/null || \
        (echo "Required executable CANNOT BE FOUND - '$cmd'" && \
        exit 1)
done

# First checking if the sdk is set up. It it isn't we quickly manage it.
if [ ! -d "${SCRIPTPATH}/siddhi-sdk-${SIDDHI_VERSION}" ]; then
    wget "${SIDDHISDK_URL}"
    unzip "${SCRIPTPATH}/siddhi-sdk-${SIDDHI_VERSION}.zip" -d "${SCRIPTPATH}/"
    wget -O "${SCRIPTPATH}/siddhi-sdk-${SIDDHI_VERSION}/lib/siddhi-python-api-proxy-${SIDDHI_VERSION}.jar" "${PYPROXY_URL}"
fi

# Making sure we are running in a python venv
if [ ! -d "${SCRIPTPATH}/.venv" ]; then
    python -m venv "${SCRIPTPATH}/.venv"
    source "${SCRIPTPATH}/.venv/bin/activate"
    pip install -r "${SCRIPTPATH}/requirements.txt"
else
    source "${SCRIPTPATH}/.venv/bin/activate"
fi

# PySiddhi needs this ENV variable to know where the sdk is located
export SIDDHISDK_HOME="${SCRIPTPATH}/siddhi-sdk-${SIDDHI_VERSION}"

# Finally, executing the python module's entrypoint
exec time -v -o "${SCRIPTPATH}/time.txt" \
     -- strace -f -c -o "${SCRIPTPATH}/strace.txt" \
     -- python "${SCRIPTPATH}/pylfa.py" "$@"
