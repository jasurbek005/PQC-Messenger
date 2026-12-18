"""Illustrative 30-day demand. No network, no credentials, no billing API."""
from argparse import ArgumentParser

parser = ArgumentParser()
parser.add_argument("--daily", type=int, default=8, help="completed files/day across pilot")
parser.add_argument("--clients", type=int, default=2, help="polling contact routes")
parser.add_argument("--poll", type=int, default=60, help="seconds between idle LIST calls per route")
parser.add_argument("--hours", type=int, default=24, help="hours online per day")
args = parser.parse_args()
if min(args.daily, args.clients, args.hours) < 0 or args.hours > 24 or args.poll < 1:
    parser.error("Use nonnegative counts, hours 0..24 and poll >= 1")
files = args.daily * 30
idle = args.clients * 30 * ((args.hours * 3600 + args.poll - 1) // args.poll)
# RESERVE, 16 PUT, COMMIT, LIST, 16 GET, COMPLETE, STATUS
calls = files * 37 + idle
payload = files * (2097152 + 16 * 16)
print(f"30 days: {files} files at 2 MiB, {args.clients} idle polling routes")
print(f"Modeled Edge calls: {calls:,} ({calls/500000:.1%} of 500,000)")
print(f"Downloaded chunk bodies: {payload/1e9:.3f} GB ({payload/5e9:.1%} of 5 GB)")
print("Excludes grants, retries, metadata, other services and transport overhead.")
if calls >= 500000 or payload >= 5e9:
    print("WARNING: modeled demand alone reaches a reference allowance.")
