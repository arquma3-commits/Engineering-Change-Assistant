"""Show every assembly and product affected by a change to one part.

    python scripts/impact.py PRT-1010
"""
import argparse
import sys

from eca.bom import Bom


def main():
    parser = argparse.ArgumentParser(description="Multi-level where-used for one part.")
    parser.add_argument("part_id")
    args = parser.parse_args()

    bom = Bom.load()
    try:
        impact = bom.where_used(args.part_id)
    except KeyError as error:
        sys.exit(error.args[0])

    print(f"Changed part: {args.part_id}  {bom.name(args.part_id)}")
    assemblies = [a for a in impact.affected if a.type != "product"]
    print(f"\nAffected assemblies ({len(assemblies)})")
    for a in assemblies:
        state = "" if a.lifecycle_state == "Released" else f"  [{a.lifecycle_state}]"
        print(f"  level {a.level}  {a.part_id}  {a.name}{state}")

    print(f"\nAffected products ({len(impact.products)})")
    for p in impact.products:
        print(f"  {p.part_id}  {p.name}")
        print(f"    path: {' -> '.join(p.path)}")

    for warning in impact.warnings:
        print(f"\nWARNING: {warning}")


if __name__ == "__main__":
    main()
