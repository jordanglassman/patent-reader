"""One-time, explicit conversion of a stopped hosted pilot's existing budget."""
import argparse
from pathlib import Path

from .odp_controls import Budget


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--initialize-automatic', type=Path, required=True, metavar='EXISTING_LEDGER')
    args = parser.parse_args()
    Budget(args.initialize_automatic, existing=True).policy(initialize=True)


if __name__ == '__main__':
    main()
