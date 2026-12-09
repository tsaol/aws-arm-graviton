#!/bin/bash
# Show progress of PySpark test boxes. Usage: ./status.sh i-aaa i-bbb   (SUMMARY=1 prints summary.json)
ID=pysbench exec "$(cd "$(dirname "$0")" && pwd)/../common/status.sh" "$@"
