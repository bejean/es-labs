#!/bin/bash

# This script is designed to run the Elastic Crawler in a Docker container.
# It requires a configuration file to specify the crawler's behavior.

# Displays the script's usage instructions and then exits.
usage() {
    echo ""
    echo "Usage: $0 -c <config_file>"
    echo ""
    echo "  -c <config_file> : Path to the crawler configuration YAML file."
    echo "  -o <output_directory> : Path to the directory where crawler output will be saved."
    echo "                          Defaults to './data/output' if not specified."
    echo "  -t <test_url> : URL to test via the crawler 'urltest' subcommand instead of running a full crawl."
    echo "  -b <crawler_source_dir> : Build the crawler image from a checkout of the crawler repository, then exit."
    echo ""
    echo "The image can be overridden with the CRAWLER_IMAGE environment variable."
    echo ""
    echo "Example: $0 -c crawler.yml"
    echo ""
    exit 1
}

# -------------
# Main Script
# -------------

# Crawler image built locally (-b) from the fork bejean/crawler, branch lab/1.1-fix579:
# upstream 1.1 + fix of elastic/crawler#579 (filenames too long, pages lost).
# Go back to docker.elastic.co/integrations/crawler once a 1.1.x release includes the fix.
# See docs/etude-comparative-journal.md (2026-11-30, pages perdues).
CRAWLER_IMAGE="${CRAWLER_IMAGE:-eslabs/crawler:1.1-fix579}"

# Initialize variables
CONFIG_FILE=""        # Stores the path to the crawler configuration file.
OUTPUT_DIR="./data/output" # Stores the path to the output directory.
TEST_URL=""           # Optional URL to test via the crawler 'urltest' subcommand.
BUILD_SRC=""          # Optional crawler checkout to build the image from.

# Parse command-line options using getopts.
# 'h' is for displaying help (no argument).
# 'c:' is for the configuration file (requires an argument).
# 'o:' is for the output directory (requires an argument).
# 'b:' is for the crawler checkout to build the image from (requires an argument).
while getopts "hc:o:t:b:" opt; do
    case ${opt} in
        h)
            usage
            ;;
        c)
            CONFIG_FILE="$OPTARG"
            echo "Configuration file specified : ${CONFIG_FILE}"
            ;;
        o)
            OUTPUT_DIR="$OPTARG"
            echo "Output directory specified   : ${OUTPUT_DIR}"
            ;;
        t)
            TEST_URL="$OPTARG"
            echo "Test URL specified           : ${TEST_URL}"
            ;;
        b)
            BUILD_SRC="$OPTARG"
            ;;
        \?) # Handles invalid options.
            echo "Error: Invalid option -${OPTARG}." >&2
            usage
            ;;
    esac
done
shift $((OPTIND - 1))

# Build the image from a crawler checkout with its public Dockerfile (jruby base image);
# Dockerfile.wolfi, used for the published image, needs Elastic's private builder image.
if [[ -n "${BUILD_SRC}" ]]; then
    [[ -f "${BUILD_SRC}/Dockerfile" && -f "${BUILD_SRC}/bin/crawler" ]] || { echo "ERROR: '${BUILD_SRC}' is not a crawler checkout." >&2; exit 1; }
    echo "Building ${CRAWLER_IMAGE} from ${BUILD_SRC} ($(git -C "${BUILD_SRC}" rev-parse --abbrev-ref HEAD 2>/dev/null))"
    docker build -f "${BUILD_SRC}/Dockerfile" -t "${CRAWLER_IMAGE}" "${BUILD_SRC}"
    exit $?
fi

# Input Validation

# Check if the configuration file path was provided.
if [[ -z "${CONFIG_FILE}" ]]; then
    echo "ERROR: Missing parameter: -c (configuration file path is required)." >&2
    usage
fi

# Check if the provided configuration file actually exists.
if [[ ! -f "${CONFIG_FILE}" ]]; then
    echo "ERROR: Configuration file '${CONFIG_FILE}' not found." >&2
    usage
fi

# --- Prepare Output Directory ---
mkdir -p "${OUTPUT_DIR}" || { echo "ERROR: Could not create output directory '${OUTPUT_DIR}'. Aborting." >&2; exit 1; }

# --- Docker Command Execution ---
CONFIG_FILENAME=$(basename "${CONFIG_FILE}")
CONFIG_FILE_DIR=$(dirname "${CONFIG_FILE}")
ABS_CONFIG_FILE_DIR=$(cd "${CONFIG_FILE_DIR}" && pwd -P) || { echo "ERROR: Could not resolve absolute path for config file directory." >&2; exit 1; }
ABS_OUTPUT_DIR=$(cd "${OUTPUT_DIR}" && pwd -P) || { echo "ERROR: Could not resolve absolute path for output directory." >&2; exit 1; }
CURRENT_HOST_UID=$(id -u)
CURRENT_HOST_GID=$(id -g)

if [[ -n "${TEST_URL}" ]]; then
    echo -e "Starting Elastic Crawler 'urltest' in Docker container...\n"
    docker run \
        --user "${CURRENT_HOST_UID}:${CURRENT_HOST_GID}" \
        -v "${ABS_CONFIG_FILE_DIR}":/config \
        -v "${ABS_OUTPUT_DIR}":/output \
        -it \
        "${CRAWLER_IMAGE}" \
        jruby bin/crawler urltest "/config/${CONFIG_FILENAME}" "${TEST_URL}"
    echo "URL test terminated."
else
    echo -e "Starting Elastic Crawler in Docker container...\n"
    docker run \
        --user "${CURRENT_HOST_UID}:${CURRENT_HOST_GID}" \
        -v "${ABS_CONFIG_FILE_DIR}":/config \
        -v "${ABS_OUTPUT_DIR}":/output \
        -it \
        "${CRAWLER_IMAGE}" \
        jruby bin/crawler crawl "/config/${CONFIG_FILENAME}"
    echo "Crawl terminated. Check the '${OUTPUT_DIR}' directory for crawler results."
fi