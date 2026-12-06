#!/bin/bash
# Show progress of StarRocks test boxes. Usage: ./status.sh i-aaa i-bbb   (SUMMARY=1 prints summary.json)
ID=srbench exec "$(cd "$(dirname "$0")" && pwd)/../common/status.sh" "$@"
