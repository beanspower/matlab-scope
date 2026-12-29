"""Source-distribution entry point, used by MATLAB when no bundled EXE is configured."""
from fastscope.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
