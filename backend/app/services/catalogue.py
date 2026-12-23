"""The starter skill catalogue: eleven categories with common skills, added once per installation.

A skill that already exists (in any letter case) is reused and never duplicated; it only gets a category when it had
none. A skill named in several categories below is created once, in the first. Administrators can rename, move,
deactivate or add anything afterwards: a marker row makes sure nothing they removed comes back."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Skill, SkillCategory, SystemSetting

MARKER = "starter_skill_catalogue"
MARKER_CONTAINERS = "starter_skill_catalogue_containers"  # what was added to the list later, once for everyone
CONTAINERS = ("Docker images, Docker containers, Dockerfile, Docker Compose, Docker volumes, Docker networking, Kubernetes Pods, "
              "Kubernetes Deployments, Kubernetes Services, Helm")
STARTER: dict[str, str] = {
    "DevOps and Cloud": "AWS, EC2, S3, IAM, VPC, Route 53, Docker, Kubernetes, Linux, Git, GitHub Actions, Jenkins, CI/CD, Terraform, Ansible, Monitoring, CloudWatch",
    "Linux Administration": "Ubuntu, Linux file systems, Users and permissions, SSH, Systemd, Bash, Cron jobs, Networking, Troubleshooting, Security hardening",
    "Docker and Kubernetes": CONTAINERS,
    "Networking": "TCP/IP, IPv4, IPv6, Subnetting, VLAN, Routing, Switching, DNS, DHCP, Firewall, VPN, Wi-Fi, Network troubleshooting",
    "CCTV and Surveillance": "IP camera configuration, Camera installation, ONVIF, RTSP, RTP, NVR, DVR, PoE, Video encoding, H.264, H.265, PTZ, CCTV troubleshooting",
    "VMS and Video Streaming": "VMS architecture, Camera registration, Live streaming, Playback, Recording schedules, Stream monitoring, Video latency, Packet loss, API integration, Device health",
    "CCTV Storage and Cloud": "NAS, NVR storage, AWS S3, Object storage, Recording retention, Upload management, Multipart upload, Backup, Lifecycle policies, Recording auditing",
    "PBX and VoIP": "IP PBX, SIP, SIP trunk, Extensions, IVR, Ring groups, Call queues, RTP, Voice codecs, VoIP networking, Call routing, PBX troubleshooting",
    "Windows and IT Support": "Windows administration, Windows Server, Active Directory, Group Policy, DNS, DHCP, PowerShell, Hardware, Troubleshooting, Helpdesk, Remote support",
    "Development and Application Support": "Python, JavaScript, TypeScript, REST APIs, FastAPI, SQL, PostgreSQL, MySQL, Debugging, Application logs, Docker",
    "Testing and QA": "Manual testing, API testing, Test cases, Bug reporting, Regression testing, Automation concepts, Postman, Test documentation",
}


def seed_starter_skills(db: Session) -> dict:
    """{categories, skills} created; both 0 when it already ran. Commits."""
    done = set(db.scalars(select(SystemSetting.key).where(SystemSetting.key.in_((MARKER, MARKER_CONTAINERS)))))
    if MARKER_CONTAINERS in done:
        return {"categories": 0, "skills": 0}
    todo = {"DevOps and Cloud": "CloudWatch", "Docker and Kubernetes": CONTAINERS} if MARKER in done else STARTER
    categories = {c.name.casefold(): c for c in db.scalars(select(SkillCategory))}
    skills = {s.name.casefold(): s for s in db.scalars(select(Skill))}
    made = {"categories": 0, "skills": 0}
    for name, listed in todo.items():
        cat = categories.get(name.casefold())
        if cat is None:
            cat = categories[name.casefold()] = SkillCategory(name=name)
            db.add(cat)
            db.flush()
            made["categories"] += 1
        for skill in (s.strip() for s in listed.split(",")):
            found = skills.get(skill.casefold())
            if found is None:
                skills[skill.casefold()] = found = Skill(name=skill, category_id=cat.id)
                db.add(found)
                made["skills"] += 1
            elif found.category_id is None:
                found.category_id = cat.id
    db.add_all(SystemSetting(key=k, value=made) for k in (MARKER, MARKER_CONTAINERS) if k not in done)
    db.commit()
    return made
