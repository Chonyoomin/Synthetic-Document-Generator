import sys

from .mcp_backend import run_job


if __name__ == '__main__':
    run_job(sys.argv[1])
