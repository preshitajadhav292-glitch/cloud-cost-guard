"""Turns a finding into words that someone new to AWS can understand."""

from app.models import Finding


def explain(finding: Finding) -> dict[str, str]:
    facts = finding.evidence
    match finding.rule:
        case "idle_ec2":
            return {
                "title": "A server nobody is using",
                "why": "It ran all week, and its CPU averaged "
                f"{facts['highest_daily_cpu']:g}% on its busiest day.",
                "kind": f"Idle EC2 server, {facts['instance_type']}",
            }
        case "oversized_ec2":
            return {
                "title": "A server bigger than it needs to be",
                "why": f"Its CPU never passed {facts['highest_cpu']:g}% in 14 days. You could save "
                f"this much with a {facts['smaller_type']}. Check its memory use first.",
                "kind": f"Oversized EC2 server, {facts['instance_type']}",
            }
        case "unattached_ebs":
            return {
                "title": "A disk attached to nothing",
                "why": f"You are paying for {facts['size_gb']} GB of storage "
                "that no server is using.",
                "kind": f"Unattached EBS volume, {facts['volume_type']}",
            }
        case "unused_eip":
            return {
                "title": "An IP address nothing is using",
                "why": f"AWS charges for {facts['public_ip']} by the hour, "
                "even though nothing uses it.",
                "kind": "Unused Elastic IP",
            }
        case "old_snapshot":
            image = facts["used_by_image"]
            return {
                "title": "An old backup copy of a disk",
                "why": f"This {facts['size_gb']} GB snapshot is {facts['age_days']} days old. "
                "The real cost may be lower, because AWS stores only what changed."
                + (f" The machine image {image} needs it." if image else ""),
                "kind": "Old EBS snapshot",
            }
    raise ValueError(f"No explanation for {finding.rule}")
