#!/bin/bash
# Show progress of ClickHouse test boxes. Usage: ./status.sh i-aaa i-bbb   (SUMMARY=1 prints summary.json)
ID=chbench exec "$(cd "$(dirname "$0")" && pwd)/../common/status.sh" "$@"
