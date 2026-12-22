"""Realistic demo organisation: ``python -m app.cli seed-demo --full [--reset-demo] [--scale 1.0]``.

Everything is created through the same service / router functions the application uses (exam engine,
scheduler, unique-paper allocation, work verification, goal verification, monthly review workflow,
development plans), with the authoritative clock moved into the past (``clock.set_now``) so derived data
- results, skill evidence, audit rows, notifications, ratings - is exactly what real usage would produce.

Demo rows are tracked two ways so they can be removed again without touching real data:
* every demo person has an e-mail address ``@demo.itap.local``;
* the ``system_settings`` row ``demo_data`` holds a manifest of the reference rows the loader created
  (departments, designations, skills, questions, assessments, projects, cycles, ...). Rows that already
  existed (e.g. a "DevOps" department from the starter framework) are reused and never deleted.

The audit log is append-only (a PostgreSQL trigger rejects DELETE), so ``--reset-demo`` cannot remove demo
users that appear in it: those accounts are anonymised, deactivated and stripped of profile/roles instead.
No password is ever written to a file: it comes from ``DEMO_PASSWORD`` or is generated and printed once.
"""
from __future__ import annotations

import os
import random
import secrets
import time as _time
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .core import clock
from .models import (Assessment, AssessmentAssignment, AssessmentInstance, AssessmentSchedule, AssessmentVersion,
                     Attempt, AttemptAnswer, AttemptAnswerHistory, AttemptEvent, AttemptQuestion, AttemptQuestionOption, AuditLog,
                     Department, DepartmentCompetency, DepartmentHistory, DepartmentMembership, Designation,
                     DesignationCompetency, DesignationDepartment, DevelopmentActivity, DevelopmentMilestone,
                     DevelopmentPlan, EmailDeliveryLog, EmailNotificationJob, EmployeeGoal, EmployeeInvitation,
                     EmployeeProfile, EmployeeSelfReview, EmployeeSkillProfile, EvaluationResult, GoalUpdate,
                     ManagerReview, MonthlyPerformanceReview, Notification, Organization, PerformanceDispute,
                     PerformanceRatingHistory, PerformanceRatingWeights, PerformanceReviewComment,
                     PerformanceReviewCycle, ProctoringEvent, ProctoringRecording, ProctoringSession,
                     ProctoringSnapshot, Project, Question, QuestionAllocation, QuestionCategory, QuestionOption,
                     RegistrationRequest, ReviewDecision, ReviewQueueItem, ReviewRatingDetail, Role, Skill,
                     SkillCategory, SkillEvidence, SkillRatingHistory, SystemSetting, User, UserRole, WorkItem,
                     WorkItemEvidence, WorkItemReview, WorkItemUpdate, WorkModule)
from .core.security import CurrentUser, hash_password, load_role_perms, new_token, validate_password_strength
from .modules.assessments import schemas as assess_schemas
from .modules.assessments import service as assess_svc
from .modules.development import schemas as dev_schemas
from .modules.development import service as dev_svc
from .modules.evaluation import service as eval_svc
from .modules.examinations import service as exam
from .modules.goals import schemas as goal_schemas
from .modules.goals import service as goal_svc
from .modules.learning_modules import schemas as lm_schemas
from .modules.learning_modules import service as lm_svc
from .modules.performance import schemas as perf_schemas
from .modules.performance import service as perf
from .modules.proctoring import service as proctoring
from .modules.question_generation import service as qgen
from .modules.question_allocation import service as allocation
from .modules.questions.service import fingerprint
from .modules.skills import service as skill_svc
from .modules.work import schemas as work_schemas
from .modules.work import service as work_svc
from .services import scheduler
from .services.audit import audit
from .services.bootstrap import bootstrap

DEMO_DOMAIN = "demo.itap.local"
MARKER_KEY = "demo_data"
IST = ZoneInfo("Asia/Kolkata")


class DemoDataExists(RuntimeError):
    pass


# =========================================================================== organisation blueprint

# name -> description, work categories, skills [(name, required level, category)], designations
# [(name, level offset vs department requirement)], projects, task templates, goal templates
DEPARTMENTS: dict[str, dict] = {
    "DevOps": {
        "description": "Cloud infrastructure, CI/CD and production operations on AWS.",
        "size": 10, "code": "OPS",
        "work_categories": ["Infrastructure", "Automation", "Incident", "Cost optimisation"],
        "skills": [("AWS", 3, "Technical"), ("Linux", 3, "Technical"), ("Networking", 3, "Technical"),
                   ("CI/CD Pipelines", 3, "Technical"), ("Monitoring & Alerting", 3, "Technical")],
        "designations": [("DevOps Engineer I", -1), ("DevOps Engineer II", 0), ("Senior DevOps Engineer", 1),
                         ("DevOps Lead", 1)],
        "projects": [("AWS Cost Optimisation FY26", "Right-size compute and storage; target 15% lower monthly spend."),
                     ("Observability Revamp", "Unified metrics, logs and traces with SLO-based alerting.")],
        "tasks": [
            ("AWS", "Infrastructure", "Right-size EC2 instances for the {svc} service in {env}"),
            ("AWS", "Cost optimisation", "Add S3 lifecycle rules to the {svc} log buckets"),
            ("AWS", "Infrastructure", "Rotate IAM access keys used by the {svc} batch jobs"),
            ("Linux", "Infrastructure", "Patch kernel and OpenSSL on {env} bastion hosts"),
            ("Linux", "Incident", "Investigate disk-full alerts on {svc} app servers"),
            ("Networking", "Infrastructure", "Tighten security-group rules for the {svc} database"),
            ("Networking", "Incident", "Diagnose intermittent DNS timeouts in {env}"),
            ("CI/CD Pipelines", "Automation", "Add canary stage to the {svc} deployment pipeline"),
            ("CI/CD Pipelines", "Automation", "Cache dependencies to cut {svc} build time"),
            ("Monitoring & Alerting", "Automation", "Create SLO burn-rate alerts for {svc}"),
            ("Monitoring & Alerting", "Incident", "Tune noisy CPU alerts on {env} cluster"),
        ],
        "goals": [("Reduce monthly AWS spend for owned services", 8, "%"),
                  ("Automate manual runbooks", 3, "runbooks"),
                  ("Close infrastructure tickets within SLA", 95, "%")],
    },
    "Support": {
        "description": "Customer support: L1/L2 ticket resolution, escalations and knowledge base.",
        "size": 10, "code": "SUP",
        "work_categories": ["Tickets", "Escalations", "Knowledge base", "Customer calls"],
        "skills": [("Troubleshooting", 3, "Technical"), ("Ticket Handling & SLAs", 3, "Technical"),
                   ("Customer Communication", 3, "Professional"), ("Escalation Management", 2, "Professional")],
        "designations": [("Support Associate", -1), ("Technical Support Engineer", 0),
                         ("Senior Technical Support Engineer", 1), ("Support Team Lead", 1)],
        "projects": [("Knowledge Base Overhaul", "Rewrite the top 50 help articles and link them from macros."),
                     ("SLA Compliance Programme", "Raise first-response SLA compliance above 95%.")],
        "tasks": [
            ("Troubleshooting", "Tickets", "Resolve login failures reported by {customer}"),
            ("Troubleshooting", "Tickets", "Reproduce report export timeout for {customer}"),
            ("Ticket Handling & SLAs", "Tickets", "Clear the P2 backlog for the {customer} account"),
            ("Ticket Handling & SLAs", "Knowledge base", "Write KB article: {topic}"),
            ("Customer Communication", "Customer calls", "Run onboarding call with {customer}"),
            ("Customer Communication", "Customer calls", "Send RCA summary to {customer}"),
            ("Escalation Management", "Escalations", "Coordinate engineering escalation for {customer}"),
            ("Escalation Management", "Escalations", "Review escalation matrix for {topic}"),
        ],
        "goals": [("Resolve tickets within SLA", 95, "%"),
                  ("Publish knowledge-base articles", 4, "articles"),
                  ("Achieve CSAT score", 4.5, "/5")],
    },
    "QA": {
        "description": "Quality assurance: test design, API and UI automation, release testing.",
        "size": 8, "code": "QA",
        "work_categories": ["Test design", "Automation", "Release testing", "Defect triage"],
        "skills": [("Test Design", 3, "Technical"), ("API Testing", 3, "Technical"), ("Test Automation", 3, "Technical"),
                   ("Regression Testing", 3, "Technical"), ("Defect Management", 2, "Technical")],
        "designations": [("QA Analyst", -1), ("Senior QA Analyst", 0), ("SDET", 1), ("QA Lead", 1)],
        "projects": [("Regression Automation Suite", "Automate the top 200 regression cases in Playwright."),
                     ("Mobile App Release 5.0 Testing", "Test plan and execution for the 5.0 mobile release.")],
        "tasks": [
            ("Test Design", "Test design", "Design test cases for the {feature} feature"),
            ("Test Design", "Test design", "Review acceptance criteria for {feature}"),
            ("API Testing", "Automation", "Write contract tests for the {svc} API"),
            ("API Testing", "Release testing", "Validate error handling of the {svc} API"),
            ("Test Automation", "Automation", "Automate {feature} regression scenarios"),
            ("Test Automation", "Automation", "Fix flaky UI tests in the {feature} suite"),
            ("Regression Testing", "Release testing", "Run regression cycle for release {release}"),
            ("Defect Management", "Defect triage", "Triage open defects for release {release}"),
        ],
        "goals": [("Automate regression test cases", 25, "test cases"),
                  ("Execute planned release test cases", 100, "%"),
                  ("Review peer test designs", 6, "reviews")],
    },
    "Platform": {
        "description": "Internal developer platform: Kubernetes, containers and infrastructure as code.",
        "size": 8, "code": "PLT",
        "work_categories": ["Kubernetes", "Infrastructure as code", "Developer experience", "Reliability"],
        "skills": [("Kubernetes", 3, "Technical"), ("Docker & Containers", 3, "Technical"),
                   ("Terraform & IaC", 3, "Technical"), ("Scripting & Automation", 3, "Technical")],
        "designations": [("Platform Engineer", 0), ("Senior Platform Engineer", 1), ("Site Reliability Engineer", 1),
                         ("Platform Lead", 1)],
        "projects": [("Kubernetes 1.31 Upgrade", "Upgrade all clusters with zero customer-facing downtime."),
                     ("Internal Developer Platform", "Self-service templates for new services.")],
        "tasks": [
            ("Kubernetes", "Kubernetes", "Add PodDisruptionBudgets for {svc}"),
            ("Kubernetes", "Reliability", "Configure HPA for {svc} in {env}"),
            ("Kubernetes", "Kubernetes", "Upgrade {env} node pool to the new AMI"),
            ("Docker & Containers", "Developer experience", "Slim the {svc} container image"),
            ("Docker & Containers", "Reliability", "Run {svc} containers as non-root"),
            ("Terraform & IaC", "Infrastructure as code", "Move {svc} infrastructure into Terraform modules"),
            ("Terraform & IaC", "Infrastructure as code", "Enable remote state locking for {env}"),
            ("Scripting & Automation", "Developer experience", "Script certificate renewal checks for {env}"),
            ("Scripting & Automation", "Developer experience", "Automate namespace bootstrap for new teams"),
        ],
        "goals": [("Migrate services to the new cluster", 5, "services"),
                  ("Keep platform SLO compliance", 99.5, "%"),
                  ("Publish self-service templates", 3, "templates")],
    },
    "Security": {
        "description": "Application and infrastructure security, IAM, vulnerability management and incident response.",
        "size": 7, "code": "SEC",
        "work_categories": ["Vulnerability management", "IAM", "Incident response", "Security review"],
        "skills": [("Application Security", 3, "Technical"), ("Network Security", 3, "Technical"),
                   ("Identity & Access Management", 3, "Technical"), ("Incident Response", 3, "Technical"),
                   ("Vulnerability Management", 3, "Technical")],
        "designations": [("Security Analyst", -1), ("Senior Security Analyst", 0), ("Security Engineer", 1),
                         ("Security Lead", 1)],
        "projects": [("SOC 2 Type II Readiness", "Collect evidence and close control gaps before the audit window."),
                     ("Vulnerability Remediation Sprint", "Burn down critical and high findings older than 30 days.")],
        "tasks": [
            ("Application Security", "Security review", "Threat-model the {svc} service"),
            ("Application Security", "Security review", "Review authentication changes in {svc}"),
            ("Network Security", "Security review", "Audit firewall rules for {env}"),
            ("Identity & Access Management", "IAM", "Quarterly access review for {svc}"),
            ("Identity & Access Management", "IAM", "Enforce MFA for {svc} admin accounts"),
            ("Incident Response", "Incident response", "Run tabletop exercise: {topic}"),
            ("Vulnerability Management", "Vulnerability management", "Remediate critical CVEs in {svc}"),
            ("Vulnerability Management", "Vulnerability management", "Triage weekly scanner findings for {env}"),
        ],
        "goals": [("Close critical vulnerabilities within SLA", 100, "%"),
                  ("Complete threat models", 2, "models"),
                  ("Complete access reviews", 4, "reviews")],
    },
}

# Work modules people own, per department: (module name, topics, skill). Names are unique across the demo so the
# template generator never produces duplicate question text.
MODULE_SPECS: dict[str, list[tuple[str, list[str], str]]] = {
    "DevOps": [
        ("Production AWS accounts", ["IAM roles", "EC2 fleets", "S3 lifecycle rules"], "AWS"),
        ("Deployment pipelines", ["Build caching", "Blue-green releases", "Pipeline secrets"], "CI/CD Pipelines"),
        ("Alerting and on-call", ["Alert routing", "SLO burn rates", "Runbook links"], "Monitoring & Alerting"),
        ("Linux build hosts", ["Kernel patching", "Disk usage", "Systemd services"], "Linux"),
    ],
    "Support": [
        ("Billing support queue", ["Refund requests", "Invoice disputes", "Plan changes"], "Ticket Handling & SLAs"),
        ("Login and SSO issues", ["Password resets", "SSO misconfiguration", "Locked accounts"], "Troubleshooting"),
        ("Enterprise escalations", ["Severity triage", "Engineering hand-off", "Customer updates"], "Escalation Management"),
        ("Data import help desk", ["CSV import errors", "Field mapping", "Large uploads"], "Troubleshooting"),
    ],
    "QA": [
        ("Checkout regression suite", ["Payment flows", "Coupon codes", "Order confirmation"], "Regression Testing"),
        ("Public API contract tests", ["Pagination", "Error responses", "Authentication"], "API Testing"),
        ("Mobile release testing", ["Device coverage", "Offline mode", "Push notifications"], "Test Design"),
        ("Test automation framework", ["Flaky tests", "Test data setup", "Parallel runs"], "Test Automation"),
    ],
    "Platform": [
        ("Kubernetes clusters", ["Node upgrades", "Pod autoscaling", "Ingress controllers"], "Kubernetes"),
        ("Terraform modules", ["State locking", "Module versioning", "Drift detection"], "Terraform & IaC"),
        ("Container base images", ["Image scanning", "Layer size", "Base image updates"], "Docker & Containers"),
        ("Developer tooling scripts", ["Bootstrap scripts", "Release tooling", "Local environments"], "Scripting & Automation"),
    ],
    "Security": [
        ("Vulnerability scanning", ["Dependency scanning", "Patch deadlines", "False positives"], "Vulnerability Management"),
        ("Access reviews", ["Quarterly reviews", "Privileged accounts", "Leaver removal"], "Identity & Access Management"),
        ("Security incident playbooks", ["Phishing reports", "Credential leaks", "Forensic evidence"], "Incident Response"),
        ("Web application reviews", ["Input validation", "Session handling", "Security headers"], "Application Security"),
    ],
}

FILLERS = {
    "svc": ["payments", "billing", "auth", "search", "notifications", "reporting", "checkout", "catalog", "analytics"],
    "env": ["production", "staging", "QA", "DR"],
    "customer": ["Acme Retail", "Globex Finance", "Initech", "Umbrella Health", "Wayne Logistics", "Stark Energy"],
    "topic": ["SSO login errors", "CSV import limits", "password reset", "ransomware on a file server",
              "lost laptop", "API rate limits", "billing disputes"],
    "feature": ["checkout", "user onboarding", "invoice export", "role management", "notifications", "search"],
    "release": ["5.0", "5.1", "5.2", "5.3", "5.4"],
}

NAMES = [
    "Vikram Malhotra", "Ananya Iyer", "Rahul Verma", "Priya Nair", "Arjun Menon", "Sneha Kulkarni", "Karan Mehta",
    "Divya Pillai", "Aditya Joshi", "Neha Gupta", "Siddharth Rao", "Pooja Desai", "Manish Agarwal", "Kavya Krishnan",
    "Nikhil Bansal", "Ritu Saxena", "Amit Chauhan", "Shreya Banerjee", "Varun Kapoor", "Meera Subramanian",
    "Harsh Singh", "Ishita Chatterjee", "Gaurav Patil", "Lakshmi Venkatesh", "Sandeep Yadav", "Tanvi Shah",
    "Abhishek Mishra", "Nandini Hegde", "Rajat Arora", "Swati Deshpande", "Kunal Bhatt", "Aishwarya Ramesh",
    "Deepak Thakur", "Pallavi Jain", "Yash Trivedi", "Bhavna Choudhary", "Mohit Sethi", "Anjali Mukherjee",
    "Rakesh Pandey", "Sonal Kothari", "Vivek Goyal", "Shruti Naidu", "Prakash Shetty", "Ankita Srivastava",
    "Tarun Kohli", "Rashmi Gowda", "Imran Qureshi", "Fatima Sheikh", "Joseph D'Souza", "Gurpreet Kaur",
]
FIRST = [n.split()[0] for n in NAMES]
LAST = [n.split()[-1] for n in NAMES]


# =========================================================================== question bank
# Questions are generated from topic tables: each mapping row becomes a single-choice question whose
# distractors are other answers from the same table, so every question has exactly one correct option.

D = {"e": "easy", "m": "medium", "h": "hard"}


@dataclass
class QSpec:
    skill: str
    qtype: str
    title: str
    options: list[str]
    correct: set[int]
    difficulty: str
    scenario: str | None = None
    explanation: str | None = None


MAPPINGS: list[tuple[str, str, str, list[tuple]]] = [
    # (default skill, title template, explanation template, rows (key, answer, difficulty[, skill]))
    ("Networking", "Which port does {k} listen on by default?", "{k} uses port {a} by default.", [
        ("SSH", "22", "e"), ("HTTP", "80", "e"), ("HTTPS", "443", "e"), ("DNS", "53", "e"), ("SMTP", "25", "m"),
        ("RDP", "3389", "m"), ("PostgreSQL", "5432", "m"), ("MySQL", "3306", "m"), ("Redis", "6379", "m"),
        ("LDAP", "389", "h"), ("LDAPS", "636", "h"), ("NTP", "123", "m"), ("SNMP", "161", "h"), ("BGP", "179", "h"),
        ("IMAP", "143", "h"), ("MongoDB", "27017", "m"),
        ("the Kubernetes API server", "6443", "m", "Kubernetes"), ("etcd (client traffic)", "2379", "h", "Kubernetes"),
        ("the kubelet API", "10250", "h", "Kubernetes"), ("Prometheus", "9090", "m", "Monitoring & Alerting"),
        ("Grafana", "3000", "e", "Monitoring & Alerting"), ("Elasticsearch (HTTP API)", "9200", "m", "Monitoring & Alerting"),
    ]),
    ("Linux", "Which Linux command is used to {k}?", "`{a}` is used to {k}.", [
        ("show disk usage per mounted filesystem", "df -h", "e"), ("show the total size of a directory tree", "du -sh", "m"),
        ("list open files and the processes holding them", "lsof", "m"), ("follow a log file as new lines are written", "tail -f", "e"),
        ("show listening sockets with their owning processes", "ss -tulpn", "m"), ("change the owner of a file", "chown", "e"),
        ("read the logs of a systemd unit", "journalctl -u", "m"), ("search files for lines matching a pattern", "grep", "e"),
        ("show memory usage in human-readable units", "free -h", "e"), ("trace the system calls of a running process", "strace -p", "h"),
        ("edit the current user's scheduled jobs", "crontab -e", "m"), ("show the kernel routing table", "ip route", "m"),
        ("find files by name under a directory", "find", "e"), ("print kernel ring-buffer messages", "dmesg", "m"),
        ("find which RPM package owns a file", "rpm -qf", "h"), ("list block devices and partitions", "lsblk", "m"),
        ("change a file's permission bits", "chmod", "e"), ("show the current user's UID and groups", "id", "m"),
        ("copy files to another host over SSH", "scp", "e"), ("show running processes with live CPU and memory use", "top", "e"),
        ("check which shared libraries a binary needs", "ldd", "h"),
    ]),
    ("AWS", "Which AWS service provides {k}?", "{a} provides {k}.", [
        ("durable object storage for files and backups", "Amazon S3", "e"),
        ("managed relational databases such as MySQL and PostgreSQL", "Amazon RDS", "e"),
        ("event-driven serverless functions", "AWS Lambda", "e"), ("DNS hosting and domain registration", "Amazon Route 53", "e"),
        ("a global content delivery network", "Amazon CloudFront", "e"), ("metrics, logs and alarms for resources", "Amazon CloudWatch", "e"),
        ("a record of API calls made in the account for auditing", "AWS CloudTrail", "m"),
        ("a fully managed key-value and document NoSQL database", "Amazon DynamoDB", "m"),
        ("fully managed message queues", "Amazon SQS", "m"), ("pub/sub notifications with fan-out to subscribers", "Amazon SNS", "m"),
        ("a managed Kubernetes control plane", "Amazon EKS", "m"), ("storage and automatic rotation of database credentials", "AWS Secrets Manager", "m"),
        ("block storage volumes for EC2 instances", "Amazon EBS", "e"), ("native infrastructure-as-code templates", "AWS CloudFormation", "m"),
        ("creation and control of encryption keys", "AWS KMS", "m"), ("a logically isolated virtual network", "Amazon VPC", "e"),
        ("continuous evaluation of resource configuration against rules", "AWS Config", "h"),
        ("threat detection from CloudTrail, VPC flow logs and DNS logs", "Amazon GuardDuty", "h"),
        ("a private container image registry", "Amazon ECR", "m"),
        ("layer-7 load balancing with path- and host-based routing", "Application Load Balancer", "m"),
    ]),
    ("Monitoring & Alerting", "Which term describes {k}?", "This is called: {a}.", [
        ("an internal target for a service level indicator (e.g. 99.9% of requests succeed)", "SLO", "m"),
        ("a measured quantity of service behaviour such as request latency", "SLI", "m"),
        ("the amount of unreliability a service may consume before releases are paused", "Error budget", "h"),
        ("the average time taken to restore service after a failure", "MTTR", "e"),
        ("the query language used by Prometheus", "PromQL", "e"),
        ("a metric type that only ever increases (or resets to zero)", "Counter", "m"),
        ("a metric type that can go up and down, such as memory in use", "Gauge", "m"),
        ("a metric type that groups observations into configurable buckets", "Histogram", "m"),
        ("alerting on what users experience rather than on internal causes", "Symptom-based alerting", "h"),
        ("a dashboard view of the latency below which 95% of requests complete", "p95 latency", "m"),
    ]),
    ("CI/CD Pipelines", "Which practice is described as {k}?", "This practice is {a}.", [
        ("releasing a new version to a small share of users before everyone", "Canary release", "e"),
        ("running two identical environments and switching all traffic at once", "Blue-green deployment", "e"),
        ("merging small changes to the main branch frequently with automated builds", "Continuous integration", "e"),
        ("automatically deploying every change that passes the pipeline to production", "Continuous deployment", "m"),
        ("separating deployment from release with runtime toggles", "Feature flags", "m"),
        ("short-lived branches merged into main at least daily", "Trunk-based development", "m"),
        ("keeping desired cluster state in Git and reconciling it automatically", "GitOps", "m"),
        ("building an artefact once and promoting the same artefact through environments", "Build once, deploy many", "h"),
        ("automatically reverting when post-deploy health checks fail", "Automated rollback", "m"),
        ("scanning dependencies and code for vulnerabilities inside the pipeline", "Shift-left security", "h"),
    ]),
    ("Kubernetes", "Which Kubernetes object would you use to {k}?", "Use a {a} to {k}.", [
        ("run identical stateless pods with rolling updates", "Deployment", "e"),
        ("run one pod on every (or every selected) node", "DaemonSet", "m"),
        ("give pods stable identities and their own persistent volumes", "StatefulSet", "m"),
        ("expose a set of pods behind a stable virtual IP", "Service", "e"),
        ("route external HTTP(S) traffic to services by host and path", "Ingress", "m"),
        ("store non-confidential configuration as key-value pairs", "ConfigMap", "e"),
        ("store sensitive values such as API tokens", "Secret", "e"), ("run a pod to completion once", "Job", "m"),
        ("run batch work on a schedule", "CronJob", "e"),
        ("scale replicas automatically on CPU or custom metrics", "HorizontalPodAutoscaler", "m"),
        ("limit how many pods may be voluntarily evicted at once", "PodDisruptionBudget", "h"),
        ("restrict which pods may talk to each other", "NetworkPolicy", "m"),
        ("cap total CPU, memory and object counts in a namespace", "ResourceQuota", "h"),
        ("request storage from a StorageClass", "PersistentVolumeClaim", "m"),
        ("grant permissions inside a single namespace", "Role", "h"),
    ]),
    ("Kubernetes", "Which kubectl command would you use to {k}?", "`{a}` is used to {k}.", [
        ("stream a pod's logs", "kubectl logs -f", "e"), ("open a shell inside a running container", "kubectl exec -it", "m"),
        ("see events and detailed state of a pod", "kubectl describe pod", "e"),
        ("roll a deployment back to its previous revision", "kubectl rollout undo", "m"),
        ("forward a local port to a pod", "kubectl port-forward", "m"),
        ("cordon a node and evict its pods for maintenance", "kubectl drain", "h"),
        ("show current CPU and memory usage of pods", "kubectl top pods", "m"), ("apply a manifest declaratively", "kubectl apply -f", "e"),
    ]),
    ("Docker & Containers", "Which Dockerfile instruction is used to {k}?", "{a} is used to {k}.", [
        ("set the base image", "FROM", "e"), ("copy files from the build context into the image", "COPY", "e"),
        ("document the port the container listens on", "EXPOSE", "m"),
        ("set the executable that always runs, with CMD supplying default arguments", "ENTRYPOINT", "h"),
        ("execute a command at build time, creating a new layer", "RUN", "e"), ("set an environment variable", "ENV", "e"),
        ("switch to a non-root user for subsequent instructions", "USER", "m"),
        ("define a command that checks the container is healthy", "HEALTHCHECK", "h"),
        ("set the working directory for following instructions", "WORKDIR", "e"),
    ]),
    ("Docker & Containers", "Which Docker command would you use to {k}?", "`{a}` is used to {k}.", [
        ("build an image from a Dockerfile", "docker build", "e"), ("list running containers", "docker ps", "e"),
        ("view a container's stdout and stderr", "docker logs", "e"), ("see the low-level JSON configuration of a container", "docker inspect", "m"),
        ("remove stopped containers, unused networks and dangling images", "docker system prune", "m"),
        ("see the layers and their sizes in an image", "docker history", "h"),
    ]),
    ("Terraform & IaC", "Which Terraform command would you run to {k}?", "`{a}` is used to {k}.", [
        ("download providers and initialise the working directory", "terraform init", "e"),
        ("preview changes without applying them", "terraform plan", "e"),
        ("only detect drift between state and real infrastructure", "terraform plan -refresh-only", "h"),
        ("rewrite configuration files in canonical style", "terraform fmt", "e"),
        ("bring an existing resource under Terraform management", "terraform import", "m"),
        ("remove a resource from state without destroying it", "terraform state rm", "h"),
        ("check configuration syntax and internal consistency", "terraform validate", "m"),
        ("print the values of root module outputs", "terraform output", "m"),
    ]),
    ("Scripting & Automation", "In shell scripting and automation, what is used to {k}?", "{a} is used to {k}.", [
        ("make a bash script exit on the first failing command", "set -e", "e"),
        ("treat references to unset variables as errors", "set -u", "m"),
        ("make a pipeline fail if any command in it fails", "set -o pipefail", "h"),
        ("read the exit status of the last command", "$?", "e"), ("get the number of arguments passed to a script", "$#", "m"),
        ("send both stdout and stderr to the same file", "> file 2>&1", "m"),
        ("locate bash portably in a script's first line", "#!/usr/bin/env bash", "m"),
        ("configure many servers with YAML playbooks over SSH", "Ansible", "e"),
        ("run external commands safely from Python", "subprocess.run", "m"),
        ("print each command before it is executed (debugging)", "set -x", "e"),
    ]),
    ("API Testing", "Which HTTP status code best indicates: {k}?", "{a} means: {k}.", [
        ("the request succeeded and the response has a body", "200 OK", "e"),
        ("a new resource was created", "201 Created", "e"),
        ("the request succeeded and there is intentionally no body", "204 No Content", "m"),
        ("the resource has permanently moved to a new URL", "301 Moved Permanently", "m"),
        ("the cached copy is still valid", "304 Not Modified", "m"),
        ("the request is malformed and cannot be parsed", "400 Bad Request", "e"),
        ("authentication is missing or invalid", "401 Unauthorized", "m"),
        ("the caller is authenticated but not allowed to do this", "403 Forbidden", "m"),
        ("the resource does not exist", "404 Not Found", "e"),
        ("the request conflicts with the current state of the resource", "409 Conflict", "h"),
        ("the body is well-formed but fails validation rules", "422 Unprocessable Entity", "h"),
        ("the client has sent too many requests", "429 Too Many Requests", "m"),
        ("an unexpected error occurred on the server", "500 Internal Server Error", "e"),
        ("a gateway received an invalid response from the upstream server", "502 Bad Gateway", "h"),
        ("the service is temporarily overloaded or down for maintenance", "503 Service Unavailable", "m"),
    ]),
    ("Test Design", "Which testing technique or type is described as: {k}?", "This is {a}: {k}.", [
        ("testing values at and just outside the edges of valid ranges", "Boundary value analysis", "e"),
        ("dividing inputs into groups expected to behave the same way", "Equivalence partitioning", "e"),
        ("modelling combinations of conditions and the resulting actions in a table", "Decision table testing", "m"),
        ("testing valid and invalid moves between system states", "State transition testing", "m"),
        ("covering every pair of parameter values with a small set of tests", "Pairwise testing", "h"),
        ("simultaneous learning, test design and execution without a script", "Exploratory testing", "e"),
        ("using experience to anticipate where defects are likely", "Error guessing", "m"),
        ("checking that the system meets business needs with real users before go-live", "User acceptance testing", "e"),
        ("measuring which code statements were executed by the tests", "Statement coverage", "h"),
        ("verifying behaviour under expected peak load", "Load testing", "m", "Regression Testing"),
        ("pushing the system beyond normal load to find its breaking point", "Stress testing", "m", "Regression Testing"),
        ("re-running tests to confirm recent changes did not break existing features", "Regression testing", "e", "Regression Testing"),
        ("a quick check that a new build's critical functions work before deeper testing", "Smoke testing", "e", "Regression Testing"),
        ("a narrow check that a specific fix or feature works after a minor change", "Sanity testing", "m", "Regression Testing"),
    ]),
    ("Test Automation", "Which term or tool matches: {k}?", "{a}: {k}.", [
        ("a pattern that wraps page interactions in reusable classes", "Page Object Model", "m"),
        ("a test double that returns canned answers", "Stub", "m"),
        ("a test double that also verifies how it was called", "Mock", "m"),
        ("a test that passes and fails intermittently without code changes", "Flaky test", "e"),
        ("a Python test framework with fixtures and parametrisation", "pytest", "e"),
        ("a browser automation tool with auto-waiting and multiple browser engines", "Playwright", "m"),
        ("Given/When/Then syntax for behaviour-driven scenarios", "Gherkin", "e"),
        ("an open-source load-testing tool that runs JMX test plans", "Apache JMeter", "m"),
        ("the command-line runner for Postman collections in CI", "Newman", "h"),
        ("running the same test against many input rows", "Data-driven testing", "m"),
    ]),
    ("Application Security", "What is the most effective primary defence against {k}?", "Against {k}: {a}.", [
        ("SQL injection", "Parameterised queries / prepared statements", "e"),
        ("stored cross-site scripting (XSS)", "Context-aware output encoding", "m"),
        ("cross-site request forgery (CSRF)", "Anti-CSRF tokens with SameSite cookies", "m"),
        ("server-side request forgery (SSRF)", "Allow-listing outbound destinations and blocking internal ranges", "h"),
        ("clickjacking", "CSP frame-ancestors / X-Frame-Options", "m"),
        ("insecure deserialisation", "Never deserialising untrusted data without integrity checks", "h"),
        ("path traversal in file downloads", "Resolving paths and checking them against an allowed base directory", "m"),
        ("credential stuffing", "Multi-factor authentication with login rate limiting", "e"),
        ("session fixation", "Issuing a new session ID after login", "h"),
        ("exposed secrets in source code", "Secret scanning plus a secrets manager", "e"),
    ]),
    ("Identity & Access Management", "Which IAM concept or standard is described as {k}?", "{a}: {k}.", [
        ("granting only the permissions needed to perform a task", "Least privilege", "e"),
        ("verifying identity with two or more independent factors", "Multi-factor authentication", "e"),
        ("an open standard for delegated authorisation with access tokens", "OAuth 2.0", "m"),
        ("an identity layer on top of OAuth 2.0 that issues ID tokens", "OpenID Connect", "m"),
        ("an XML-based federation standard common in enterprise SSO", "SAML 2.0", "m"),
        ("assigning permissions to roles instead of individual users", "RBAC", "e"),
        ("periodically confirming that users still need their access", "Access recertification", "h"),
        ("temporary elevated access granted only when needed", "Just-in-time access", "h"),
        ("a protocol for automatic user provisioning between an IdP and SaaS apps", "SCIM", "h"),
    ]),
    ("Network Security", "Which security control is described as {k}?", "{a}: {k}.", [
        ("filtering traffic by IP address, port and protocol", "Firewall", "e"),
        ("inspecting HTTP traffic for attacks such as SQL injection", "Web application firewall", "e"),
        ("splitting the network into zones to limit lateral movement", "Network segmentation", "m"),
        ("detecting suspicious traffic and alerting without blocking it", "Intrusion detection system (IDS)", "m"),
        ("detecting and blocking malicious traffic inline", "Intrusion prevention system (IPS)", "m"),
        ("an encrypted tunnel giving remote users access to a private network", "VPN", "e"),
        ("an isolated zone hosting internet-facing services", "DMZ", "m"),
        ("never trusting by network location and verifying every request", "Zero Trust", "m"),
        ("a DNS policy telling receivers how to handle mail failing SPF/DKIM", "DMARC", "h"),
        ("absorbing volumetric floods before they reach the origin", "DDoS scrubbing service", "m"),
    ]),
    ("Incident Response", "In the incident response lifecycle, which phase covers {k}?", "{k} belongs to: {a}.", [
        ("isolating affected hosts to stop the spread", "Containment", "e"),
        ("removing malware and closing the exploited weakness", "Eradication", "m"),
        ("restoring systems to normal operation under close monitoring", "Recovery", "m"),
        ("writing the lessons-learned report and improving controls", "Post-incident activity", "e"),
        ("building playbooks, contact lists and on-call rotas in advance", "Preparation", "e"),
        ("triaging alerts to confirm an incident and its scope", "Detection and analysis", "m"),
    ]),
    ("Vulnerability Management", "Which term describes {k}?", "{a}: {k}.", [
        ("a public identifier for a specific known vulnerability", "CVE", "e"),
        ("a standard 0-10 severity score for vulnerabilities", "CVSS", "e"),
        ("a vulnerability exploited before a vendor fix exists", "Zero-day", "m"),
        ("an inventory of the components and versions inside software", "SBOM", "m"),
        ("analysing source code for flaws without running it", "SAST", "m"),
        ("testing a running application from the outside", "DAST", "m"),
        ("checking third-party dependencies for known vulnerabilities", "Software composition analysis", "m"),
        ("an authorised simulated attack to find exploitable weaknesses", "Penetration test", "e"),
        ("CISA's list of vulnerabilities known to be exploited in the wild", "KEV catalog", "h"),
    ]),
    ("Ticket Handling & SLAs", "Which support term describes {k}?", "{a}: {k}.", [
        ("the time from ticket creation to the first agent reply", "First response time", "e"),
        ("the time taken to fully resolve a ticket", "Resolution time", "e"),
        ("the share of tickets resolved in the first interaction", "First contact resolution", "m"),
        ("a post-ticket survey score of customer satisfaction", "CSAT", "e"),
        ("how likely customers are to recommend the product (-100 to 100)", "NPS", "m"),
        ("a contract defining measurable service targets for the customer", "SLA", "e"),
        ("an internal agreement between teams that supports an SLA", "OLA", "h"),
        ("a known issue with a documented workaround", "Known error", "m"),
        ("finding and removing the underlying cause of recurring incidents", "Problem management", "m"),
        ("restoring normal service as quickly as possible", "Incident management", "e"),
        ("a user request for something standard, such as access or a licence", "Service request", "m"),
    ]),
]

SINGLES: list[tuple] = [
    # (skill, title, correct, [3 distractors], difficulty)
    ("Troubleshooting", "What is the first step in a structured troubleshooting approach?",
     "Define the problem precisely and gather symptoms", ["Apply the most common fix immediately",
                                                         "Escalate to engineering", "Reinstall the application"], "e"),
    ("Troubleshooting", "A page loads for you but not for the customer. Which question narrows the cause fastest?",
     "Which browser, network and exact URL are they using, and what error do they see?",
     ["Have they tried another product?", "Do they have admin rights on their laptop?", "How long have they been a customer?"], "e"),
    ("Troubleshooting", "Which tool shows failed network requests and script errors in the customer's browser?",
     "Browser developer tools (Network and Console tabs)", ["Task Manager", "Disk Cleanup", "The OS update centre"], "e"),
    ("Troubleshooting", "A customer's issue began right after a release. What is the most useful next step?",
     "Check the release notes and known issues for related changes", ["Ask the customer to wait a week",
                                                                      "Roll back the release yourself", "Close the ticket as a duplicate"], "m"),
    ("Troubleshooting", "Why should you try to reproduce an issue before escalating it?",
     "It confirms the problem and gives engineering exact steps and data",
     ["Escalations are not allowed without a reproduction", "It delays the customer's expectations", "It closes the ticket faster"], "m"),
    ("Troubleshooting", "Which detail is most useful for correlating a customer error with server logs?",
     "The request/correlation ID and exact timestamp with time zone", ["The customer's job title", "The browser theme",
                                                                         "The screen resolution"], "h"),
    ("Customer Communication", "Which reply best shows empathy to a frustrated customer during an outage?",
     "I understand this has blocked your team; here is what we are doing and I will update you by 3 PM.",
     ["Please calm down, it is not a big deal.", "This is not our fault.", "Please read the documentation."], "e"),
    ("Customer Communication", "How should you close a resolved ticket?",
     "Confirm the fix with the customer and summarise the resolution and next steps",
     ["Close it silently to protect resolution time", "Close it and ask them to open a new one if needed",
      "Leave it open indefinitely"], "e"),
    ("Customer Communication", "What is the best channel for a long, complex technical explanation?",
     "A clear written update with numbered steps, optionally followed by a call",
     ["A single SMS", "A public social-media reply", "An internal note on the ticket"], "m"),
    ("Customer Communication", "Which phrase should you avoid in customer updates?",
     "\"That's impossible\" without any explanation", ["\"Here is what we have found so far\"",
                                                        "\"I will update you by 3 PM\"", "\"Thank you for the details\""], "m"),
    ("Escalation Management", "When should a ticket be escalated to the next tier?",
     "When it exceeds your authority or skills, or the SLA is at risk, per the escalation matrix",
     ["Whenever the customer is polite", "Only after the SLA has been breached", "Never; support must solve everything"], "e"),
    ("Escalation Management", "What is a functional escalation?", "Transferring the ticket to a team with the required expertise",
     ["Involving management because of business impact", "Lowering the ticket priority", "Merging duplicate tickets"], "m"),
    ("Escalation Management", "What is a hierarchical escalation?",
     "Involving management because of impact, risk or customer dissatisfaction",
     ["Moving the ticket to a specialist team", "Merging related tickets", "Auto-closing stale tickets"], "m"),
    ("Escalation Management", "Which document defines who to contact at each escalation level and how fast?",
     "The escalation matrix", ["The release notes", "The privacy policy", "The product roadmap"], "e"),
    ("Escalation Management", "After escalating, who keeps the customer updated by default?",
     "The original support owner, until a handover is explicitly agreed",
     ["Nobody until engineering resolves it", "The engineering on-call", "The sales account manager"], "m"),
    ("Defect Management", "What does defect severity describe?", "The impact of the defect on the system or its users",
     ["How soon the defect must be fixed", "Who reported the defect", "Which sprint the defect belongs to"], "e"),
    ("Defect Management", "Which status means a fix is deployed and verified by QA?", "Closed (verified)",
     ["New", "Deferred", "Rejected"], "e"),
    ("Defect Management", "What is defect leakage?", "Defects found in production that escaped earlier test phases",
     ["Defects logged in the wrong project", "Defects that were rejected as duplicates", "Defects fixed without a test"], "m"),
    ("Defect Management", "What is the main purpose of root cause analysis for escaped defects?",
     "Prevent similar defects by fixing the process gap that let them through",
     ["Identify which developer to blame", "Reduce the number of open tickets", "Lower the defect severity"], "m"),
    ("Regression Testing", "What should drive the selection of tests for a time-boxed regression cycle?",
     "Risk: business-critical paths and areas touched by the changes", ["Alphabetical order of test names",
                                                                        "Tests that passed last time", "The newest tests only"], "m"),
]

TRUE_FALSE: list[tuple] = [
    # (skill, statement, is_true, difficulty)
    ("Linux", "SIGKILL (kill -9) can be caught and handled by the receiving process.", False, "m"),
    ("Linux", "A hard link cannot span two different filesystems.", True, "h"),
    ("Linux", "chmod 750 gives the group read and execute permission.", True, "m"),
    ("AWS", "Security groups are stateful: return traffic for an allowed inbound connection is allowed automatically.", True, "m"),
    ("AWS", "Network ACLs are stateless and evaluate rules in rule-number order.", True, "h"),
    ("AWS", "An S3 bucket name only needs to be unique within your own AWS account.", False, "e"),
    ("AWS", "An EBS volume can be attached to an instance in a different Availability Zone.", False, "m"),
    ("Networking", "TCP guarantees ordered delivery of bytes, while UDP does not.", True, "e"),
    ("Networking", "A /24 IPv4 subnet provides 254 usable host addresses.", True, "e"),
    ("Networking", "DNS uses only TCP for all queries.", False, "m"),
    ("Monitoring & Alerting", "Every warning-level log line should page the on-call engineer.", False, "e"),
    ("Monitoring & Alerting", "p99 latency is the value below which 99% of requests complete.", True, "m"),
    ("CI/CD Pipelines", "In a canary release, the new version receives 100% of traffic immediately.", False, "e"),
    ("CI/CD Pipelines", "Secrets should be written into the pipeline definition so they are versioned with the code.", False, "e"),
    ("Kubernetes", "A failing liveness probe causes the kubelet to restart the container.", True, "m"),
    ("Kubernetes", "A failing readiness probe removes the pod from Service endpoints without restarting it.", True, "m"),
    ("Kubernetes", "By default, pods in the same namespace cannot communicate unless a NetworkPolicy allows it.", False, "h"),
    ("Kubernetes", "If you delete a pod owned by a Deployment, its ReplicaSet creates a replacement.", True, "e"),
    ("Docker & Containers", "Each RUN instruction in a Dockerfile creates a new image layer.", True, "m"),
    ("Docker & Containers", "Multi-stage builds help produce smaller final images.", True, "e"),
    ("Docker & Containers", "Containers on the same host share the host's kernel.", True, "e"),
    ("Terraform & IaC", "Terraform state can contain secrets in plain text and must be protected.", True, "m"),
    ("Terraform & IaC", "terraform plan changes real infrastructure.", False, "e"),
    ("Scripting & Automation", "An idempotent script leaves the same end state no matter how many times it runs.", True, "e"),
    ("Scripting & Automation", "In bash, variables are expanded inside single quotes.", False, "m"),
    ("Test Design", "Exhaustive testing of every possible input is practical for most real applications.", False, "e"),
    ("Test Design", "Every test case should state a clear expected result.", True, "e"),
    ("API Testing", "PUT is idempotent according to HTTP semantics.", True, "m"),
    ("API Testing", "POST requests are idempotent by definition.", False, "m"),
    ("API Testing", "A 2xx status code alone proves that the response body is correct.", False, "e"),
    ("Test Automation", "Automated UI tests should completely replace manual exploratory testing.", False, "e"),
    ("Test Automation", "Hard-coded sleeps are a common cause of slow and flaky UI tests.", True, "m"),
    ("Defect Management", "Severity describes business urgency, while priority describes technical impact.", False, "m"),
    ("Defect Management", "A good bug report includes steps to reproduce, expected result and actual result.", True, "e"),
    ("Regression Testing", "Previously fixed high-severity bugs are good candidates for automated regression tests.", True, "e"),
    ("Ticket Handling & SLAs", "An SLA first-response target is met by an automatic acknowledgement e-mail alone.", False, "m"),
    ("Ticket Handling & SLAs", "A P1 incident normally has a shorter response target than a P3 request.", True, "e"),
    ("Ticket Handling & SLAs", "Internal notes on a ticket are visible to the customer.", False, "e"),
    ("Escalation Management", "After a ticket is escalated, the customer should still receive regular status updates.", True, "e"),
    ("Customer Communication", "Technical jargon makes customer updates clearer for most customers.", False, "e"),
    ("Customer Communication", "Acknowledging the customer's business impact before troubleshooting helps build trust.", True, "e"),
    ("Troubleshooting", "Changing several settings at once makes it easier to identify which change fixed the issue.", False, "m"),
    ("Application Security", "Storing passwords as unsalted MD5 hashes is acceptable if the database is private.", False, "e"),
    ("Application Security", "Client-side validation alone is enough to prevent injection attacks.", False, "e"),
    ("Network Security", "TLS 1.0 is deprecated and should be disabled.", True, "m"),
    ("Identity & Access Management", "MFA still protects an account after its password is leaked in a breach.", True, "e"),
    ("Identity & Access Management", "Service accounts should share one password across environments for simplicity.", False, "e"),
    ("Vulnerability Management", "A CVSS v3 base score of 9.8 is rated Critical.", True, "m"),
    ("Incident Response", "Evidence such as logs should be preserved before systems are rebuilt.", True, "m"),
    ("Incident Response", "Security through obscurity is sufficient as the primary control.", False, "e"),
]

MULTIPLE: list[tuple] = [
    # (skill, title, correct options, wrong options, difficulty)
    ("AWS", "Which of the following are AWS managed database services?", ["Amazon RDS", "Amazon DynamoDB", "Amazon Aurora"],
     ["Amazon CloudFront", "Amazon Route 53"], "m"),
    ("AWS", "Which measures reduce the blast radius of compromised AWS credentials?",
     ["Least-privilege IAM policies", "MFA on privileged users", "Short-lived role credentials"],
     ["Long-lived root access keys", "One IAM user shared by the whole team"], "h"),
    ("Linux", "Which commands can show which process is listening on port 8080?", ["ss -tulpn", "lsof -i :8080", "netstat -tulpn"],
     ["chmod 8080", "df -h"], "m"),
    ("Networking", "Which of the following are private IPv4 ranges defined in RFC 1918?", ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"],
     ["8.8.8.0/24", "100.64.0.0/10"], "m"),
    ("Monitoring & Alerting", "Which are the four golden signals of monitoring?", ["Latency", "Traffic", "Errors", "Saturation"],
     ["Number of dashboards", "Server brand"], "m"),
    ("CI/CD Pipelines", "Which practices make a deployment pipeline safer?",
     ["Automated tests before deploy", "Progressive rollout with automatic rollback", "Immutable build artefacts"],
     ["Manual edits on production servers", "Skipping tests for hotfixes by default"], "m"),
    ("Kubernetes", "Which are valid reasons for a pod to stay in Pending?",
     ["Insufficient CPU or memory on all nodes", "An unbound PersistentVolumeClaim", "A node selector that matches no node"],
     ["A failing liveness probe", "The container exited with code 0"], "h"),
    ("Kubernetes", "Which Kubernetes objects are namespaced?", ["Pod", "Service", "ConfigMap"], ["Node", "PersistentVolume"], "h"),
    ("Docker & Containers", "Which practices reduce a container image's attack surface?",
     ["Use minimal base images", "Run as a non-root user", "Drop build tools with multi-stage builds"],
     ["Install an SSH server in every image", "Always use the latest tag"], "m"),
    ("Terraform & IaC", "Which are good practices for Terraform state in a team?",
     ["A remote backend with state locking", "Encrypting state at rest"],
     ["Committing terraform.tfstate to Git", "Editing state files by hand"], "m"),
    ("Scripting & Automation", "Which bash options make scripts fail fast on errors?", ["set -e", "set -u", "set -o pipefail"],
     ["set -x", "set +e"], "m"),
    ("API Testing", "Which HTTP methods are idempotent by definition?", ["GET", "PUT", "DELETE"], ["POST", "PATCH"], "m"),
    ("Test Design", "Which are black-box test design techniques?",
     ["Equivalence partitioning", "Boundary value analysis", "Decision table testing"], ["Statement coverage", "Branch coverage"], "m"),
    ("Test Automation", "Which practices reduce flaky automated UI tests?",
     ["Explicit waits on conditions", "Isolated test data per test", "Stable selectors such as data-test ids"],
     ["Fixed sleep() calls", "Tests that depend on execution order"], "m"),
    ("Regression Testing", "Which are good candidates for the automated regression suite?",
     ["Critical user journeys", "Stable core business rules"], ["One-off visual experiments", "Features being removed next week"], "m"),
    ("Defect Management", "Which fields are essential in a good defect report?",
     ["Steps to reproduce", "Expected vs actual result", "Environment and build version"],
     ["The tester's opinion of the developer", "Unrelated feature requests"], "e"),
    ("Escalation Management", "Which information should you collect before escalating a technical ticket?",
     ["Exact error messages or screenshots", "Steps to reproduce and affected accounts", "Time of occurrence and impact"],
     ["The customer's password", "Only the ticket title"], "e"),
    ("Customer Communication", "Which elements belong in a good incident status update to customers?",
     ["What is affected", "What is being done", "When the next update will come"],
     ["Which colleague caused the incident", "Unverified root-cause speculation"], "e"),
    ("Application Security", "Which are effective defences against cross-site scripting (XSS)?",
     ["Context-aware output encoding", "Content Security Policy", "Allow-list input validation"],
     ["Hiding the source code", "Using POST instead of GET"], "m"),
    ("Identity & Access Management", "Which of these are authentication factors?",
     ["Something you know (password)", "Something you have (hardware key)", "Something you are (fingerprint)"],
     ["Something you want", "Your job title"], "e"),
    ("Network Security", "Which controls limit lateral movement after a host is compromised?",
     ["Network segmentation", "Host-based firewalls", "Least-privilege service accounts"],
     ["Larger flat subnets", "Shared local administrator passwords"], "m"),
    ("Incident Response", "Which should be preserved as evidence during a security incident?",
     ["Relevant logs", "Memory images of affected hosts", "A timeline of actions taken"],
     ["Only the final report", "Nothing until the systems are rebuilt"], "m"),
    ("Vulnerability Management", "Which factors should influence vulnerability remediation priority?",
     ["CVSS severity", "Known active exploitation", "Exposure of the affected asset"],
     ["Alphabetical order of CVE IDs", "When the scanner was installed"], "m"),
]

SCENARIOS: list[tuple] = [
    # (skill, qtype, title, scenario, correct, [3 distractors], difficulty)
    ("AWS", "scenario", "What is the most likely cause?",
     "An EC2 instance in a private subnet cannot download OS updates. Its security group allows all outbound traffic.",
     "The private subnet's route table has no route to a NAT gateway",
     ["The instance has no Elastic IP", "An S3 bucket policy denies access", "The instance role lacks AdministratorAccess"], "m"),
    ("Linux", "scenario", "What explains the discrepancy?",
     "df shows /var at 100% but du on /var adds up to only 40% of the disk. An application was restarted last week.",
     "A deleted file is still held open by a running process (check lsof +L1)",
     ["The inode table is corrupt and needs fsck right now", "Swap space is full", "The filesystem is mounted read-only"], "h"),
    ("Networking", "scenario", "What should you check first?",
     "A server reaches an internal API by IP address but not by its hostname. Other servers resolve it fine.",
     "DNS resolution on that host (resolv.conf, nslookup/dig)",
     ["The API's TLS certificate", "Whether the API process is running", "The server's CPU usage"], "m"),
    ("Monitoring & Alerting", "scenario", "What is the best improvement?",
     "On-call engineers receive about 200 alerts per night; most resolve on their own within minutes.",
     "Make alerts actionable and symptom-based with sensible thresholds and durations; send the rest to dashboards",
     ["Mute the pager at night", "Hire more on-call engineers", "Lower thresholds so problems are caught earlier"], "m"),
    ("CI/CD Pipelines", "scenario", "What should you do first?",
     "Five minutes after a production release the error rate for checkout jumps from 0.2% to 9%.",
     "Roll back to the last known good version, then investigate", ["Hot-patch the code directly on the servers",
                                                                     "Wait an hour to see if it settles", "Restart the database cluster"], "e"),
    ("AWS", "scenario", "Which change reduces cost with the least effort?",
     "An S3 bucket holds millions of log objects that are almost never read after 30 days; storage cost keeps growing.",
     "Add a lifecycle rule to transition objects to infrequent-access/Glacier classes and expire old ones",
     ["Enable S3 Transfer Acceleration", "Copy the objects to EBS volumes", "Turn on Requester Pays for internal teams"], "m"),
    ("Linux", "scenario", "What is the most likely cause of the delay?",
     "SSH logins to a server take about 30 seconds before the password prompt appears; the network is otherwise fast.",
     "sshd is doing reverse-DNS (UseDNS) or GSSAPI lookups that time out",
     ["The client CPU is too slow", "The private key is too long", "The bash history file is too large"], "h"),
    ("Kubernetes", "scenario", "What should you look at first?",
     "After a configuration change, a pod is in CrashLoopBackOff.",
     "kubectl logs --previous and kubectl describe pod to see why the last container exited",
     ["Delete the namespace and redeploy", "Scale the deployment to zero permanently", "Increase the replica count"], "e"),
    ("Kubernetes", "scenario", "What does this status indicate?",
     "A pod is repeatedly restarted and kubectl describe shows 'Last State: Terminated, Reason: OOMKilled'.",
     "The container exceeded its memory limit; fix the leak or adjust requests/limits",
     ["The CPU limit is too low", "The liveness probe path is wrong", "The image pull secret is missing"], "m"),
    ("Kubernetes", "scenario", "What is the most likely cause?",
     "A new deployment's pods are stuck in ImagePullBackOff; the image is in a private registry.",
     "A missing or wrong imagePullSecret / registry credentials", ["The node's /tmp is full",
                                                                   "The Service selector does not match", "The HPA is misconfigured"], "e"),
    ("Kubernetes", "scenario", "Why does the Service have no endpoints?",
     "Pods are Running and Ready, but `kubectl get endpoints api` shows none and requests to the Service time out.",
     "The Service selector labels do not match the pod labels", ["kube-proxy must be reinstalled",
                                                                  "The Ingress class is missing", "The namespace quota is exceeded"], "m"),
    ("Docker & Containers", "scenario", "How do you make rebuilds faster?",
     "Every source-code change makes `docker build` reinstall all dependencies, taking eight minutes.",
     "Copy the dependency manifest and install dependencies before copying the rest of the source",
     ["Always build with --no-cache", "Put every command in one RUN line", "Use a larger base image"], "m"),
    ("Terraform & IaC", "scenario", "How do you avoid the replacement?",
     "After renaming a resource block in code, terraform plan wants to destroy and recreate the production database.",
     "Add a moved block (or terraform state mv) mapping the old address to the new one",
     ["Delete the state file and re-apply", "Run apply twice", "Rename the database in the cloud console"], "h"),
    ("Scripting & Automation", "scenario", "What is the most likely cause?",
     "A backup script works when run by hand but fails every night when run from cron with 'command not found'.",
     "Cron runs with a minimal environment and PATH; use absolute paths or set PATH in the script",
     ["Cron cannot run bash scripts", "The server time zone is wrong", "The script must be owned by root"], "m"),
    ("Test Design", "scenario", "Which set of values applies boundary value analysis best?",
     "An age field must accept values from 18 to 60 inclusive.",
     "17, 18, 60, 61", ["20, 30, 40, 50", "0 and 100", "18 only"], "e"),
    ("API Testing", "scenario", "How should you treat this behaviour?",
     "For invalid input the API returns HTTP 200 with {\"error\": \"invalid email\"} in the body.",
     "Report a defect: invalid input should return a 4xx (400/422) with a structured error",
     ["Pass the test because the status is 200", "Only check the response time", "Ignore it because the UI shows the message"], "m"),
    ("Regression Testing", "scenario", "How do you plan the regression?",
     "The release is tomorrow and you have only four hours for a regression cycle that normally takes two days.",
     "Risk-based selection: critical paths and areas touched by the changes first",
     ["Run tests alphabetically until time runs out", "Skip regression for this release", "Re-run only tests that passed last time"], "m"),
    ("Defect Management", "scenario", "What should you do?",
     "A developer marks your bug 'cannot reproduce'. You can still reproduce it on the staging build.",
     "Add exact environment, data, logs or a video and steps, then discuss it with the developer",
     ["Reopen it without new information", "Close the bug", "Escalate to the manager immediately"], "e"),
    ("Test Automation", "scenario", "What is the right response?",
     "A UI test fails about one run in ten, only on CI.",
     "Investigate timing and data isolation, replace fixed sleeps with condition waits, quarantine while fixing",
     ["Add ten automatic retries and move on", "Delete the test", "Run CI less often"], "m"),
    ("API Testing", "scenario", "What is the best fix to test for?",
     "A paginated endpoint returns some items twice across pages while new records are being inserted.",
     "Cursor (keyset) pagination on a stable sort order, tested with concurrent inserts",
     ["A larger page size", "Client-side caching of all pages", "Ignoring duplicates in the UI"], "h"),
    ("Troubleshooting", "situation", "What should you do first?",
     "One customer reports the dashboard is very slow only for their account; other customers are unaffected.",
     "Gather details (time, actions, data volume) and reproduce with their account data",
     ["Restart the production servers", "Escalate immediately without details", "Ask them to clear the cache and close the ticket"], "e"),
    ("Ticket Handling & SLAs", "situation", "What is the right action?",
     "A P1 ticket arrives ten minutes before your shift ends.",
     "Acknowledge within SLA, start triage and do a documented warm hand-off to the next shift",
     ["Leave it for the next shift", "Close it as a duplicate", "Lower its priority so the SLA is not breached"], "e"),
    ("Escalation Management", "situation", "How should you respond?",
     "After three unsuccessful fixes the customer demands to speak to a manager.",
     "Acknowledge the frustration, summarise what was tried and escalate per process with full context",
     ["Refuse the escalation", "Transfer the call without notes", "Promise a refund to calm them down"], "m"),
    ("Customer Communication", "situation", "What should your update contain?",
     "During an outage with no known root cause yet, a customer asks for an exact ETA.",
     "What is known, what is being done, no guesses, and when the next update will come",
     ["An optimistic ETA to reassure them", "Nothing until it is fixed", "Blame the cloud provider"], "e"),
    ("Troubleshooting", "situation", "What is the best next step?",
     "Several customers in one region cannot log in; customers elsewhere are fine.",
     "Check for a regional incident (CDN, DNS, identity provider) and correlate with monitoring",
     ["Ask each customer to reset their password", "Ask them to reinstall the app", "Close the tickets as user error"], "m"),
    ("Ticket Handling & SLAs", "situation", "What reduces the repeat contacts?",
     "The same how-to question has been asked 30 times this week.",
     "Write or update a knowledge-base article and link it in the support macros",
     ["Reply to each ticket individually from scratch", "Ignore the tickets", "Ask product to remove the feature"], "e"),
    ("Application Security", "scenario", "What is the correct remediation?",
     "A penetration test shows raw SQL error messages when a quote character is entered on the login page.",
     "Use parameterised queries and show generic errors while logging details server-side",
     ["Block the quote character in the browser", "Rename the database tables", "Hide the login page from search engines"], "m"),
    ("Incident Response", "scenario", "What is the first action?",
     "EDR alerts that a file server is rapidly encrypting files and renaming them with a new extension.",
     "Isolate the host from the network and follow the ransomware playbook",
     ["Reboot the server", "Pay the ransom quickly", "Delete the encrypted files"], "e"),
    ("Identity & Access Management", "scenario", "What should be done?",
     "A former employee's account was used to sign in yesterday, two weeks after their last day.",
     "Disable the account, revoke sessions and keys, investigate the access and fix the offboarding gap",
     ["Only change the account password", "Ignore it if nothing looks changed", "Delete the sign-in logs"], "m"),
    ("Vulnerability Management", "scenario", "How do you prioritise?",
     "A critical CVE with a public exploit affects a library in an internet-facing service. A patch is available.",
     "Patch the internet-facing service now and verify with a rescan",
     ["Wait for the quarterly patch window", "Disable the scanner rule", "Accept the risk without review"], "m"),
    ("Network Security", "scenario", "What is the correct fix?",
     "A cloud database's port 5432 is reachable from 0.0.0.0/0.",
     "Restrict inbound access to the application subnets/security groups and require TLS",
     ["Change the port to 5433", "Rely on the database password", "Add a login banner"], "m"),
    ("Application Security", "scenario", "Which vulnerability is this and how is it prevented?",
     "A webhook feature fetches user-supplied URLs; an attacker submits http://169.254.169.254/latest/meta-data/.",
     "SSRF: allow-list destinations, block internal/metadata ranges and enforce IMDSv2",
     ["XSS: encode the output", "CSRF: add tokens", "Clickjacking: add X-Frame-Options"], "h"),
]


def build_question_bank(rng: random.Random) -> list[QSpec]:
    out: list[QSpec] = []
    for skill, tmpl, expl, rows in MAPPINGS:
        answers = list(dict.fromkeys(r[1] for r in rows))
        for r in rows:
            key, ans, diff = r[0], r[1], r[2]
            opts = [ans] + rng.sample([a for a in answers if a != ans], 3)
            rng.shuffle(opts)
            out.append(QSpec(r[3] if len(r) > 3 else skill, "single", tmpl.format(k=key), opts, {opts.index(ans)},
                             D[diff], explanation=expl.format(k=key, a=ans)))
    for skill, title, correct, wrong, diff in SINGLES:
        opts = [correct] + list(wrong)
        rng.shuffle(opts)
        out.append(QSpec(skill, "single", title, opts, {opts.index(correct)}, D[diff]))
    for skill, stmt, truth, diff in TRUE_FALSE:
        out.append(QSpec(skill, "true_false", stmt, ["True", "False"], {0 if truth else 1}, D[diff],
                         explanation=f"The statement is {'true' if truth else 'false'}."))
    for skill, title, right, wrong, diff in MULTIPLE:
        opts = list(right) + list(wrong)
        rng.shuffle(opts)
        out.append(QSpec(skill, "multiple", f"{title} (select all that apply)", opts, {opts.index(x) for x in right},
                         D[diff], explanation="Correct: " + "; ".join(right) + "."))
    for skill, qtype, title, scenario, correct, wrong, diff in SCENARIOS:
        opts = [correct] + list(wrong)
        rng.shuffle(opts)
        out.append(QSpec(skill, qtype, title, opts, {opts.index(correct)}, D[diff], scenario=scenario,
                         explanation=correct + "."))
    return out


# =========================================================================== loader

@dataclass
class Person:
    user: User
    dept: str | None
    designation: str
    manager_id: int | None
    ability: float
    trend: float
    role: str  # director | head | lead | member | invited
    cu: CurrentUser | None = None
    leaves: bool = False
    skills: list[int] = field(default_factory=list)


def _ist(d: date, hh: int = 10, mm: int = 0) -> datetime:
    return datetime.combine(d, time(hh, mm), tzinfo=IST).astimezone(timezone.utc)


def _month_add(d: date, months: int) -> date:
    m = d.month - 1 + months
    return date(d.year + m // 12, m % 12 + 1, 1)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class DemoLoader:
    def __init__(self, db: Session, scale: float = 1.0, history_days: int = 91, review_months: int = 5,
                 seed: int | None = None, password: str | None = None, out=print):
        self.db, self.scale, self.history_days, self.review_months = db, scale, history_days, review_months
        self.rng = random.Random(seed)
        self.out = out
        self.password = password
        self.now = clock.now()
        self.hist_start = self.now - timedelta(days=history_days)
        first_review_month = _month_add(self.now.date().replace(day=1), -review_months)
        self.setup_at = _ist(min(first_review_month, self.hist_start.date()) - timedelta(days=12), 9)
        self.ids: dict[str, list[int]] = {}
        self.reused: dict[str, dict] = {"departments": {}}
        self.people: list[Person] = []
        self.by_id: dict[int, Person] = {}
        self.dept_ids: dict[str, int] = {}
        self.skill_ids: dict[str, int] = {}
        self.skill_dept: dict[str, str] = {}
        self.cat_ids: dict[str, int] = {}
        self.desig_ids: dict[str, int] = {}
        self.projects: dict[str, list[int]] = {}
        self.assessments: dict[str, int] = {}
        self.unique_reports: list[dict] = []
        self.stats: dict[str, int] = {}
        self.setting: SystemSetting | None = None

    # ------------------------------------------------------------------ plumbing

    def at(self, dt: datetime) -> datetime:
        """Move the clock, never past the real 'now'."""
        dt = min(dt, self.now - timedelta(seconds=30))
        clock.set_now(dt)
        return dt

    def track(self, kind: str, *ids: int) -> None:
        self.ids.setdefault(kind, []).extend(int(i) for i in ids)

    def bump(self, key: str, n: int = 1) -> None:
        self.stats[key] = self.stats.get(key, 0) + n

    def save_manifest(self, status: str) -> None:
        value = {"status": status, "scale": self.scale, "loaded_at": self.now.isoformat(), "domain": DEMO_DOMAIN,
                 "ids": {k: sorted(set(v)) for k, v in self.ids.items()}, "reused": self.reused}
        if self.setting is None:
            self.setting = self.db.scalar(select(SystemSetting).where(SystemSetting.key == MARKER_KEY))
            if self.setting is None:
                self.setting = SystemSetting(key=MARKER_KEY, value=value)
                self.db.add(self.setting)
        self.setting.value = value
        self.db.commit()

    def cu(self, uid: int) -> CurrentUser:
        p = self.by_id.get(uid)
        if p and p.cu:
            return p.cu
        user = self.db.get(User, uid)
        rp = load_role_perms(self.db, uid)
        c = CurrentUser(user, set(rp), set().union(*rp.values()) if rp else set(), rp)
        if p:
            p.cu = c
        return c

    def head_of(self, p: Person) -> Person:
        """The department head (performance reviewer/approver); the director for heads."""
        if p.role in ("head", "director") or not p.dept:
            return self.director
        return next(x for x in self.people if x.dept == p.dept and x.role == "head")

    def fill(self, text: str) -> str:
        for k, vals in FILLERS.items():
            text = text.replace("{" + k + "}", self.rng.choice(vals))
        return text

    @property
    def active(self) -> list[Person]:
        return [p for p in self.people if p.role != "invited"]

    @property
    def staff(self) -> list[Person]:
        """Active people inside departments (everyone except the director and invitees)."""
        return [p for p in self.people if p.role not in ("invited", "director")]

    # ------------------------------------------------------------------ run

    def run(self) -> dict:
        t0 = _time.perf_counter()
        steps = [("organisation", self.build_org), ("people", self.build_people), ("skills", self.baseline_skills),
                 ("question bank", self.build_questions), ("projects", self.build_projects),
                 ("assessments", self.build_assessments), ("examinations", self.simulate_exams),
                 ("proctoring reviews", self.review_flags), ("work items", self.simulate_work),
                 ("goals", self.simulate_goals), ("development plans", self.simulate_development),
                 ("skill progression", self.skill_progression), ("monthly reviews", self.simulate_reviews),
                 ("work modules", self.build_work_modules), ("finishing", self.finish)]
        self.save_manifest("loading")
        timings = {}
        for name, fn in steps:
            s = _time.perf_counter()
            try:
                fn()
            except Exception:
                self.db.rollback()
                self.save_manifest("failed")  # --reset-demo can still remove what was created
                raise
            self.db.commit()
            self.save_manifest("loading")
            timings[name] = round(_time.perf_counter() - s, 1)
            self.out(f"  {name:<20} {timings[name]:>7.1f}s")
        self.save_manifest("complete")
        summary = demo_counts(self.db)
        summary["seconds"] = round(_time.perf_counter() - t0, 1)
        summary["timings"] = timings
        summary["unique_paper_instances"] = len(self.unique_reports)
        summary["director_login"] = self.director.user.email
        return summary

    # ------------------------------------------------------------------ organisation

    def build_org(self) -> None:
        db = self.db
        self.at(self.setup_at)
        org = db.scalar(select(Organization))
        self.org = org
        cats = {}
        for name in ("Technical", "Professional"):
            c = db.scalar(select(SkillCategory).where(SkillCategory.name == name))
            if not c:
                c = SkillCategory(name=name, description=f"{name} competencies")
                db.add(c)
                db.flush()
                self.track("skill_categories", c.id)
            cats[name] = c.id
        offsets = {}
        for dname, spec in DEPARTMENTS.items():
            dept = db.scalar(select(Department).where(Department.organization_id == org.id, Department.name == dname))
            if dept:
                self.reused["departments"][str(dept.id)] = {"head_user_id": dept.head_user_id,
                                                            "manager_user_id": dept.manager_user_id}
            else:
                dept = Department(organization_id=org.id, name=dname, description=spec["description"],
                                  work_categories=spec["work_categories"],
                                  assessment_categories=["Weekly check", "Monthly examination"],
                                  targets=f"Close all {dname} work within its due date; hold required skill levels.")
                db.add(dept)
                db.flush()
                self.track("departments", dept.id)
                audit(db, None, "department.create", "department", dept.id, new={"name": dname, "source": "demo"})
            self.dept_ids[dname] = dept.id
            for sname, lvl, cat in spec["skills"]:
                sk = db.scalar(select(Skill).where(func.lower(Skill.name) == sname.lower()))
                if not sk:
                    sk = Skill(name=sname, category_id=cats[cat], default_required_level=lvl,
                               description=f"{sname} for the {dname} team",
                               evaluation_criteria="Assessment results, verified work quality and manager observation.")
                    db.add(sk)
                    db.flush()
                    self.track("skills", sk.id)
                self.skill_ids[sname] = sk.id
                self.skill_dept[sname] = dname
                if not db.scalar(select(DepartmentCompetency.id).where(DepartmentCompetency.department_id == dept.id,
                                                                       DepartmentCompetency.skill_id == sk.id)):
                    dc = DepartmentCompetency(department_id=dept.id, skill_id=sk.id, required_level=lvl)
                    db.add(dc)
                    db.flush()
                    self.track("department_competencies", dc.id)
            for desig_name, off in spec["designations"]:
                d = self._designation(desig_name)
                offsets[desig_name] = off
                if not db.scalar(select(DesignationDepartment.id).where(DesignationDepartment.designation_id == d.id,
                                                                        DesignationDepartment.department_id == dept.id)):
                    link = DesignationDepartment(designation_id=d.id, department_id=dept.id)
                    db.add(link)
                    db.flush()
                    self.track("designation_departments", link.id)
                for sname, lvl, _ in spec["skills"]:
                    sid = self.skill_ids[sname]
                    if not db.scalar(select(DesignationCompetency.id).where(DesignationCompetency.designation_id == d.id,
                                                                            DesignationCompetency.skill_id == sid)):
                        dc = DesignationCompetency(designation_id=d.id, skill_id=sid, required_level=_clamp(lvl + off, 1, 5))
                        db.add(dc)
                        db.flush()
                        self.track("designation_competencies", dc.id)
            c = db.scalar(select(QuestionCategory).where(QuestionCategory.name == dname,
                                                         QuestionCategory.department_id == dept.id))
            if not c:
                c = QuestionCategory(name=dname, department_id=dept.id)
                db.add(c)
                db.flush()
                self.track("question_categories", c.id)
            self.cat_ids[dname] = c.id
        self._designation("Director of Engineering")
        # Support weighs delivered work more heavily than the organisation default.
        sup = self.dept_ids["Support"]
        if not db.scalar(select(PerformanceRatingWeights.id).where(PerformanceRatingWeights.department_id == sup,
                                                                   PerformanceRatingWeights.designation_id.is_(None))):
            w = PerformanceRatingWeights(department_id=sup, weights={"skills": 25, "work": 40, "goals": 20,
                                                                     "assessments": 10, "learning": 5})
            db.add(w)
            db.flush()
            self.track("rating_weights", w.id)
        db.commit()

    def _designation(self, name: str) -> Designation:
        d = self.db.scalar(select(Designation).where(Designation.organization_id == self.org.id, Designation.name == name))
        if not d:
            d = Designation(organization_id=self.org.id, name=name, description=f"{name} role",
                            responsibilities=["Deliver assigned work to the agreed quality",
                                              "Keep required skills at or above the expected level"])
            self.db.add(d)
            self.db.flush()
            self.track("designations", d.id)
        self.desig_ids[name] = d.id
        return d

    # ------------------------------------------------------------------ people

    def _names(self):
        used = set()
        for n in NAMES:
            used.add(n)
            yield n
        while True:  # larger scales: combine first and last names
            n = f"{self.rng.choice(FIRST)} {self.rng.choice(LAST)}"
            if n not in used:
                used.add(n)
                yield n

    def build_people(self) -> None:
        db = self.db
        pw = self.password
        pw_hash = hash_password(pw)
        role_ids = {r.code: r.id for r in db.scalars(select(Role))}
        names = self._names()
        taken_emails = set(db.scalars(select(func.lower(User.email))))
        taken_codes = set(c for c in db.scalars(select(EmployeeProfile.employee_code)) if c)
        seq = [1000]

        def make(dept: str | None, desig: str, role: str, manager_id: int | None, roles: list[str],
                 invited: bool = False) -> Person:
            name = next(names)
            local = "".join(ch for ch in name.lower().replace(" ", ".") if ch.isalnum() or ch == ".")
            email, k = f"{local}@{DEMO_DOMAIN}", 2
            while email in taken_emails:
                email, k = f"{local}{k}@{DEMO_DOMAIN}", k + 1
            taken_emails.add(email)
            seq[0] += 1
            while f"DEMO-{seq[0]}" in taken_codes:
                seq[0] += 1
            code = f"DEMO-{seq[0]}"
            if invited:
                joined = (self.now - timedelta(days=self.rng.randint(1, 6))).date()
            elif role in ("director", "head"):
                joined = (self.setup_at - timedelta(days=self.rng.randint(700, 1095))).date()
            else:
                joined = (self.setup_at - timedelta(days=self.rng.randint(30, 1000))).date()
            u = User(organization_id=self.org.id, email=email, full_name=name,
                     password_hash=None if invited else pw_hash, status="invited" if invited else "active",
                     email_verified=not invited)
            db.add(u)
            db.flush()
            db.add(EmployeeProfile(user_id=u.id, employee_code=code, department_id=self.dept_ids.get(dept) if dept else None,
                                   designation_id=self.desig_ids[desig], manager_id=manager_id, joining_date=joined,
                                   phone=f"+91 9{self.rng.randint(100000000, 999999999)}"))
            if dept:
                db.add(DepartmentMembership(user_id=u.id, department_id=self.dept_ids[dept],
                                            designation_id=self.desig_ids[desig],
                                            started_at=datetime.combine(joined, time(9), tzinfo=IST)))
            for code_ in set(roles) | {"employee"}:
                db.add(UserRole(user_id=u.id, role_id=role_ids[code_]))
            if invited:
                _, h = new_token()
                db.add(EmployeeInvitation(user_id=u.id, token_hash=h, purpose="activation",
                                          expires_at=self.now + timedelta(hours=72)))
            audit(db, None, "employee.create", "user", u.id,
                  new={"email": email, "department": dept, "designation": desig, "source": "demo"})
            ability = _clamp(self.rng.betavariate(3, 2.6), 0.15, 0.97)
            if role in ("head", "lead", "director"):
                ability = _clamp(ability + 0.1, 0.2, 0.97)
            p = Person(u, dept, desig, manager_id, ability, self.rng.uniform(-0.04, 0.12), role)
            self.people.append(p)
            self.by_id[u.id] = p
            return p

        self.director = make(None, "Director of Engineering", "director", None,
                             ["org_admin", "assessment_manager", "exam_reviewer", "department_head"])
        for dname, spec in DEPARTMENTS.items():
            n = max(3, round(spec["size"] * self.scale))
            desigs = [d for d, _ in spec["designations"]]
            head = make(dname, desigs[3], "head", self.director.user.id, ["department_head"])
            lead = make(dname, desigs[2], "lead", head.user.id, ["team_lead"]) if n >= 5 else None
            for i in range(n - (2 if lead else 1)):
                mgr = lead.user.id if lead and i % 3 != 2 else head.user.id
                make(dname, self.rng.choice(desigs[:3] if dname != "Platform" else desigs[:2]), "member", mgr, [])
            dept = db.get(Department, self.dept_ids[dname])
            dept.head_user_id = head.user.id
            dept.manager_user_id = (lead or head).user.id
        # A couple of new joiners who have not activated their account yet, and one leaver (deactivated at the end).
        for dname in ("Support", "QA"):
            head = next(p for p in self.people if p.dept == dname and p.role == "head")
            make(dname, DEPARTMENTS[dname]["designations"][0][0], "invited", head.user.id, [], invited=True)
        leaver = [p for p in self.people if p.dept == "Support" and p.role == "member"]
        if leaver:
            leaver[-1].leaves = True
        for p in self.people:
            if p.role != "invited":
                p.user.last_login_at = self.now - timedelta(hours=self.rng.randint(2, 24 * 9))
        db.commit()
        self.bump("people", len(self.people))

    # ------------------------------------------------------------------ skills

    def baseline_skills(self) -> None:
        db = self.db
        self.at(self.setup_at + timedelta(days=2))
        for p in self.active:
            req = skill_svc.required_skills(db, p.user.id)
            p.skills = list(req)
            rater = p.manager_id or p.user.id
            for sid, r in req.items():
                a = p.ability
                delta = self.rng.choice([-2, -1, -1, -1, 0] if a < 0.45 else [-1, -1, 0, 0, 1] if a < 0.75 else [-1, 0, 0, 1])
                level = _clamp(r["required"] + delta, 1, 5)
                skill_svc.set_rating(db, rater, p.user.id, sid, "official", level,
                                     "Baseline calibration when the team moved to TALVO")
                skill_svc.set_rating(db, rater, p.user.id, sid, "manager", _clamp(level + self.rng.choice([0, 0, 0, 1, -1]), 1, 5),
                                     "Manager assessment at baseline")
                skill_svc.set_rating(db, p.user.id, p.user.id, sid, "self", _clamp(level + self.rng.choice([0, 0, 1, 1, -1]), 1, 5),
                                     "Self assessment at baseline")
        db.commit()

    # ------------------------------------------------------------------ questions

    def build_questions(self) -> None:
        db = self.db
        self.at(self.setup_at + timedelta(days=1))
        bank = build_question_bank(self.rng)
        author = self.director.user.id
        ids = []
        for spec in bank:
            dname = self.skill_dept[spec.skill]
            fp = fingerprint(spec.title + (" " + spec.scenario if spec.scenario else ""), spec.options)
            q = Question(qtype=spec.qtype, title=spec.title, scenario=spec.scenario, difficulty=spec.difficulty,
                         marks=2 if spec.difficulty == "hard" else 1,
                         negative_marks=0 if spec.qtype == "true_false" else 0.25,
                         skill_id=self.skill_ids[spec.skill], category_id=self.cat_ids[dname], explanation=spec.explanation,
                         fingerprint=fp, tags=["demo", dname.lower()], created_by=author)
            db.add(q)
            db.flush()
            q.root_id = q.id
            for i, text in enumerate(spec.options):
                db.add(QuestionOption(question_id=q.id, position=i, text=text, is_correct=i in spec.correct))
            ids.append(q.id)
        audit(db, author, "question.bulk_create", "question", None, new={"count": len(ids), "source": "demo"})
        self.track("questions", *ids)
        db.commit()
        self.bump("questions", len(ids))

    def build_projects(self) -> None:
        db = self.db
        self.at(self.setup_at + timedelta(days=1))
        for dname, spec in DEPARTMENTS.items():
            for name, desc in spec["projects"]:
                pr = Project(name=name, department_id=self.dept_ids[dname], description=desc)
                db.add(pr)
                db.flush()
                self.track("projects", pr.id)
                self.projects.setdefault(dname, []).append(pr.id)
        db.commit()

    # ------------------------------------------------------------------ assessments

    def _pool(self, **filters) -> list[Question]:
        q = select(Question).where(Question.id.in_(self.ids["questions"]))
        for k, v in filters.items():
            q = q.where(getattr(Question, k) == v)
        return list(self.db.scalars(q))

    def _skill_rules(self, skills: list[str], per: int) -> list[dict]:
        return [{"skill_id": self.skill_ids[s], "count": min(per, len(self._pool(skill_id=self.skill_ids[s])))}
                for s in skills]

    def _targets(self, depts: list[str]) -> dict:
        reused = [d for d in depts if str(self.dept_ids[d]) in self.reused["departments"]]
        if not reused:
            return {"department_ids": [self.dept_ids[d] for d in depts]}
        # Departments that existed before the demo may hold real people: target demo people explicitly.
        return {"department_ids": [self.dept_ids[d] for d in depts if d not in reused],
                "user_ids": [p.user.id for p in self.staff if p.dept in reused]}

    def build_assessments(self) -> None:
        db = self.db
        self.at(self.setup_at + timedelta(days=3))
        admin = self.cu(self.director.user.id)
        start = self.hist_start.astimezone(IST).date()
        plat = self.cat_ids["Platform"]
        headcount = sum(1 for p in self.staff if p.dept == "Platform")
        unique_rules = []
        for diff, want in (("easy", 2), ("medium", 3), ("hard", 1)):
            n = min(want, len(self._pool(category_id=plat, difficulty=diff)) // max(1, headcount))
            if n:
                unique_rules.append({"category_id": plat, "difficulty": diff, "count": n})
        base_sec = {"shuffle_questions": True, "shuffle_options": True, "negative_marking": True}
        defs = [
            ("devops_weekly", "DevOps Weekly Skills Check", "weekly", "DevOps", "normal",
             {**base_sec, "duration_minutes": 20, "pass_percentage": 60,
              "blueprint": self._skill_rules([s for s, *_ in DEPARTMENTS["DevOps"]["skills"]], 2)},
             ("weekly", {"weekdays": [1], "times": ["10:00"], "window_minutes": 480})),
            ("support_weekly", "Support Process & Troubleshooting Quiz", "weekly", "Support", "normal",
             {**base_sec, "duration_minutes": 15, "pass_percentage": 60,
              "blueprint": self._skill_rules([s for s, *_ in DEPARTMENTS["Support"]["skills"]], 2)},
             ("weekly", {"weekdays": [2], "times": ["11:00"], "window_minutes": 420})),
            ("qa_weekly", "QA Weekly Testing Fundamentals", "weekly", "QA", "normal",
             {**base_sec, "duration_minutes": 20, "pass_percentage": 60, "multi_select": {"mode": "partial"},
              "blueprint": self._skill_rules([s for s, *_ in DEPARTMENTS["QA"]["skills"]], 2)},
             ("weekly", {"weekdays": [3], "times": ["10:30"], "window_minutes": 480})),
            ("platform_weekly", "Platform Weekly Unique Paper", "weekly", "Platform", "normal",
             {**base_sec, "duration_minutes": 15, "pass_percentage": 55, "paper_mode": "unique", "lookback_days": 0,
              "blueprint": unique_rules},
             ("weekly", {"weekdays": [4], "times": ["15:00"], "window_minutes": 300})),
            ("security_monthly", "Security Monthly Proctored Examination", "monthly", "Security", "proctored",
             {**base_sec, "duration_minutes": 30, "pass_percentage": 65, "navigation": "sequential",
              "blueprint": self._skill_rules([s for s, *_ in DEPARTMENTS["Security"]["skills"]], 3)},
             ("monthly", {"month_days": [15], "times": ["11:00"], "window_minutes": 360})),
            ("eng_monthly", "Engineering Monthly Fundamentals", "monthly", None, "normal",
             {**base_sec, "duration_minutes": 25, "pass_percentage": 50, "result_policy": "after_close",
              "blueprint": self._skill_rules(["Networking", "Linux", "Application Security", "Incident Response",
                                              "Troubleshooting"], 2)},
             ("monthly", {"month_days": [25], "times": ["14:00"], "window_minutes": 1440})),
            ("ir_drill", "Incident Response Readiness Drill", "one_time", None, "normal",
             {**base_sec, "duration_minutes": 20, "pass_percentage": 60,
              "blueprint": self._skill_rules(["Incident Response", "Monitoring & Alerting", "Troubleshooting"], 3)},
             None),
        ]
        for key, name, kind, dname, mode, settings, sched in defs:
            depts = [dname] if dname else (list(DEPARTMENTS) if key == "eng_monthly" else ["DevOps", "Platform", "Security", "Support"])
            body = assess_schemas.AssessmentIn(
                name=name, kind=kind, mode=mode, department_id=self.dept_ids[dname] if dname else None,
                description=f"{name}: {', '.join(depts)}.", settings={**settings, "reminders_minutes": [1440, 60]},
                targets=self._targets(depts))
            a = assess_svc.create_assessment(db, admin, body)
            self.track("assessments", a["id"])
            self.assessments[key] = a["id"]
            assess_svc.publish(db, admin, a["id"])
            if sched:
                freq, rule = sched
                assess_svc.create_schedule(db, admin, a["id"], assess_schemas.ScheduleIn(
                    frequency=freq, rule={**rule, "start_date": start.isoformat()}, timezone="Asia/Kolkata"))
        # A template assessment so the template library is not empty.
        t = assess_svc.create_assessment(db, admin, assess_schemas.AssessmentIn(
            name="New-joiner Linux & Networking Baseline", kind="skill", mode="normal", is_template=True,
            settings={**base_sec, "duration_minutes": 20, "blueprint": self._skill_rules(["Linux", "Networking"], 5)},
            targets={}))
        self.track("assessments", t["id"])
        db.commit()

    def _open_drill(self) -> None:
        """One-off drill that opened two hours ago and stays open for three days: 'open now' screens."""
        opens = (self.now - timedelta(hours=2)).astimezone(IST).replace(tzinfo=None, second=0, microsecond=0)
        self.at(self.now - timedelta(hours=5))
        assess_svc.create_schedule(self.db, self.cu(self.director.user.id), self.assessments["ir_drill"], assess_schemas.ScheduleIn(
            frequency="once", rule={"once_at": opens.isoformat(), "window_minutes": 3 * 24 * 60}, timezone="Asia/Kolkata"))

    # ------------------------------------------------------------------ examinations

    def _schedules(self) -> list[AssessmentSchedule]:
        return list(self.db.scalars(select(AssessmentSchedule).where(
            AssessmentSchedule.assessment_id.in_(list(self.assessments.values())))))

    def simulate_exams(self) -> None:
        db = self.db
        t = _ist(self.hist_start.astimezone(IST).date(), 0)
        drill_created = False
        while t < self.now:
            self.at(t)
            for s in self._schedules():
                scheduler.generate_for_schedule(db, s)
            end = min(t + timedelta(days=7), self.now)
            if not drill_created and end >= self.now - timedelta(hours=5):
                self._open_drill()
                drill_created = True
            insts = list(db.scalars(select(AssessmentInstance).where(
                AssessmentInstance.assessment_id.in_(list(self.assessments.values())),
                AssessmentInstance.opens_at >= t, AssessmentInstance.opens_at < end,
                AssessmentInstance.status == "scheduled").order_by(AssessmentInstance.opens_at)))
            for inst in insts:
                self._simulate_instance(inst)
            self.at(end)
            scheduler.close_finished_instances(db)
            t = end
        db.commit()

    def _simulate_instance(self, inst: AssessmentInstance) -> None:
        db = self.db
        version = db.get(AssessmentVersion, inst.version_id)
        settings = exam.merged_settings(version.settings)
        opens, closes = clock.aware(inst.opens_at), clock.aware(inst.closes_at)
        dur = timedelta(minutes=int(settings["duration_minutes"]))
        if settings["paper_mode"] == "unique":
            self.at(opens - timedelta(hours=1))
            try:
                self.unique_reports.append(allocation.allocate(db, inst, actor_id=self.director.user.id))
                db.commit()
            except HTTPException as e:  # pool shortage: the scheduler has already told the managers
                db.rollback()
                self.out(f"    ! unique paper allocation for instance {inst.id}: {e.detail}")
        live = closes > self.now
        plan = []
        for asg in db.scalars(select(AssessmentAssignment).where(AssessmentAssignment.instance_id == inst.id,
                                                                 AssessmentAssignment.status == "assigned")):
            p = self.by_id.get(asg.user_id)
            if not p:
                continue
            r = self.rng.random()
            miss = 0.04 + (1 - p.ability) * 0.08
            outcome = "missed" if r < miss else "timeout" if r < miss + 0.03 else "normal"
            latest = closes - dur - timedelta(minutes=5)
            start = opens + timedelta(seconds=self.rng.uniform(120, max(300, (latest - opens).total_seconds())))
            plan.append((start, p, outcome))
        plan.sort(key=lambda x: x[0])
        in_progress_left = False
        for start, p, outcome in plan:
            if outcome == "missed":
                continue
            if live:
                if start > self.now - dur - timedelta(minutes=3):
                    if (not in_progress_left and version.mode == "normal" and start < self.now
                            and self.rng.random() < 0.5):
                        self._take(inst, p, version, settings, self.now - timedelta(minutes=8), "in_progress")
                        in_progress_left = True
                    continue
            self._take(inst, p, version, settings, start, outcome)

    def _answer(self, aq: AttemptQuestion, opts: list[AttemptQuestionOption], ability: float) -> list[int]:
        correct = [o.id for o in opts if o.is_correct]
        wrong = [o.id for o in opts if not o.is_correct]
        p = {"easy": 0.55 + 0.4 * ability, "medium": 0.35 + 0.5 * ability, "hard": 0.15 + 0.55 * ability}[aq.difficulty]
        if self.rng.random() < 0.04:
            return []
        if self.rng.random() < p:
            return correct
        if aq.qtype == "multiple":
            sel = self.rng.sample(correct, max(1, len(correct) - 1)) + self.rng.sample(wrong, self.rng.randint(0, 1))
            return sorted(set(sel))
        return [self.rng.choice(wrong)]

    def _take(self, inst, p: Person, version, settings, start: datetime, outcome: str) -> None:
        db = self.db
        clock.set_now(start - timedelta(minutes=2))
        if version.mode == "proctored":
            db.add(ProctoringSession(user_id=p.user.id, instance_id=inst.id, camera_ok=True, microphone_ok=True,
                                     consent_given=True, recording_consent=False, consent_text_version="2024-1",
                                     checked_at=clock.now(), user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126"))
            db.commit()
        clock.set_now(start)
        try:
            attempt = exam.start_attempt(db, p.user, inst.id, user_agent="Mozilla/5.0 (demo browser)")
            exam_session = exam.resume_session(db, attempt)  # raw session token (only its hash is stored)
        except HTTPException as e:
            db.rollback()
            self.out(f"    ! {p.user.full_name} could not start instance {inst.id}: {e.detail}")
            return
        self.bump("attempts")
        progress = (start - self.hist_start).total_seconds() / max(1, (self.now - self.hist_start).total_seconds())
        ability = _clamp(p.ability + p.trend * progress + self.rng.gauss(0, 0.06), 0.05, 0.99)
        aqs = list(db.scalars(select(AttemptQuestion).where(AttemptQuestion.attempt_id == attempt.id)
                              .order_by(AttemptQuestion.position)))
        deadline = clock.aware(attempt.deadline_at)
        t = start
        stop_at = len(aqs)
        if outcome in ("timeout", "in_progress"):
            stop_at = self.rng.randint(len(aqs) // 3, max(len(aqs) // 3 + 1, len(aqs) - 2))
        violation = flags = False
        if version.mode == "proctored":
            self.bump("proctored_attempts")
            k = self.stats["proctored_attempts"]
            violation = k % 6 == 3 and outcome == "normal"  # about one in six ends with an automatic submission
            flags = k % 3 == 1 or self.rng.random() < 0.15
        for i, aq in enumerate(aqs[:stop_at]):
            t += timedelta(seconds=self.rng.uniform(25, 75) * (1.6 if aq.scenario else 1.0))
            if t >= deadline - timedelta(seconds=20) or (outcome == "in_progress" and t >= self.now - timedelta(seconds=40)):
                break
            clock.set_now(t)
            if settings["navigation"] != "free":
                exam.update_navigation(db, attempt.id, p.user.id, exam_session, aq.position)
            opts = list(db.scalars(select(AttemptQuestionOption).where(AttemptQuestionOption.attempt_question_id == aq.id)))
            sel = self._answer(aq, opts, ability)
            if sel:
                exam.save_answer(db, attempt.id, p.user.id, exam_session, aq.id, sel)
            if flags and i == 2:
                self._proctor(attempt, t)
            if violation and i == 3:
                for k in range(3):
                    clock.set_now(t + timedelta(seconds=10 + 20 * k))
                    proctoring.record_proctoring_event(db, db.get(Attempt, attempt.id), "tab_switch",
                                                 details={"hidden_ms": self.rng.randint(4000, 30000)})
                self.bump("violation_submissions")
                return
        if outcome == "in_progress":
            self.bump("attempts_in_progress")
            return
        if outcome == "timeout":
            clock.set_now(deadline + timedelta(seconds=5))
            exam.ensure_closed_if_expired(db, db.get(Attempt, attempt.id))
            self.bump("auto_submitted")
            return
        clock.set_now(t + timedelta(seconds=self.rng.uniform(10, 60)))
        exam.submit_attempt(db, attempt.id, "manual", actor_id=p.user.id)

    def _proctor(self, attempt: Attempt, t: datetime) -> None:
        db = self.db
        a = db.get(Attempt, attempt.id)
        kind = [0.8, 0.1, 0.9, 0.5][self.stats.get("proctoring_flags", 0) % 4]
        if kind < 0.45:
            proctoring.record_proctoring_event(db, a, "tab_switch", details={"hidden_ms": self.rng.randint(1500, 9000)})
        elif kind < 0.7:
            proctoring.record_proctoring_event(db, a, "window_blur", details={"blur_ms": self.rng.randint(1000, 6000)})
        elif kind < 0.85:
            proctoring.record_proctoring_event(db, a, "multiple_faces", source="ai", confidence=round(self.rng.uniform(0.55, 0.93), 2),
                                         explanation="Two faces detected in the webcam frame for about 4 seconds.")
        else:
            proctoring.record_proctoring_event(db, a, "face_not_visible", source="ai", confidence=round(self.rng.uniform(0.6, 0.9), 2),
                                         explanation="No face detected for 12 seconds; the candidate may have left the desk.")
        self.bump("proctoring_flags")

    def review_flags(self) -> None:
        """Resolve most proctoring review items like an examination reviewer would; leave recent ones open."""
        db = self.db
        reviewer = self.cu(self.director.user.id)
        attempt_ids = select(Attempt.id).join(AssessmentInstance, AssessmentInstance.id == Attempt.instance_id).where(
            AssessmentInstance.assessment_id.in_(list(self.assessments.values())))
        items = list(db.scalars(select(ReviewQueueItem).where(ReviewQueueItem.attempt_id.in_(attempt_ids),
                                                              ReviewQueueItem.status == "open").order_by(ReviewQueueItem.id)))
        # Assessment Reviewers only act on cases assigned to them (D-009): the demo's reviewer is assigned every
        # demo case first, as an assessment manager would. Idempotent: an existing assignment is never changed.
        for it in items:
            if it.assigned_to is None:
                it.assigned_to = reviewer.id
        db.flush()
        for it in items:
            att = db.get(Attempt, it.attempt_id)
            when = clock.aware(att.submitted_at or att.started_at) + timedelta(days=self.rng.uniform(0.5, 2.5))
            if when > self.now - timedelta(days=2) or self.rng.random() < 0.25:
                continue  # stays in the queue
            self.at(when)
            if it.item_type == "auto_termination":
                decision, note = "confirmed", "Three tab switches during the attempt; candidate was warned twice. Submission stands."
            else:
                decision, note = self.rng.choice([
                    ("false_positive", "Second face was a reflection on the window behind the candidate."),
                    ("technical_issue", "Webcam dropped frames; no misconduct observed in the snapshots."),
                    ("confirmed", "Candidate looked away to a second screen repeatedly; recorded for the manager.")])
            eval_svc.decide(db, reviewer, it.id, decision, note, None)
        # One question dispute raised by an employee, as the exam screen would record it.
        att = db.scalar(select(Attempt).where(Attempt.id.in_(attempt_ids), Attempt.status == "evaluated")
                        .order_by(Attempt.submitted_at.desc()))
        if att:
            aq = db.scalar(select(AttemptQuestion).where(AttemptQuestion.attempt_id == att.id).order_by(AttemptQuestion.position))
            self.at(clock.aware(att.submitted_at) + timedelta(minutes=20))
            item = ReviewQueueItem(item_type="question_dispute", attempt_id=att.id, question_id=aq.question_id,
                                   raised_by=att.user_id, summary=f"Q{aq.position + 1}: {aq.title[:200]}\nEmployee: "
                                   "Two options look correct depending on the environment; please review the wording.")
            db.add(item)
            db.flush()
            audit(db, att.user_id, "exam.dispute", "review_queue", item.id, new={"reason": "ambiguous wording"})
            db.commit()

    # ------------------------------------------------------------------ work

    def simulate_work(self) -> None:
        db = self.db
        span = self.history_days
        for p in self.staff:
            mgr = self.cu(p.manager_id)
            me = self.cu(p.user.id)
            spec = DEPARTMENTS[p.dept]
            n = max(4, round(span / self.rng.uniform(5.5, 8)))
            for _ in range(n):
                skill, category, tmpl = self.rng.choice(spec["tasks"])
                assigned = self.now - timedelta(days=self.rng.uniform(1, span))
                due = (assigned + timedelta(days=self.rng.choice([3, 5, 7, 7, 10, 14]))).astimezone(IST).date()
                self.at(assigned)
                seq = self.rng.randint(1000, 9999)
                w = work_svc.create_work(db, mgr, work_schemas.WorkIn(
                    title=f"{spec['code']}-{seq}: {self.fill(tmpl)}", assignee_id=p.user.id, project_id=self.rng.choice(
                        self.projects[p.dept] + [None]), work_category=category, skill_id=self.skill_ids[skill],
                    priority=self.rng.choice(["low", "medium", "medium", "high", "critical"]),
                    difficulty=self.rng.choice([1, 2, 2, 3]), due_date=due,
                    expected_outcome="Change merged, deployed and documented; ticket updated with evidence.",
                    acceptance_criteria="Peer-reviewed, tested in staging, no open follow-ups.", force=True))
                self._work_flow(w["id"], p, mgr, me, clock.aware(assigned), due)
                self.bump("work_items")
        db.commit()

    def _work_flow(self, wid: int, p: Person, mgr: CurrentUser, me: CurrentUser, assigned: datetime, due: date) -> None:
        db = self.db
        due_dt = _ist(due, 18)
        past = due_dt < self.now - timedelta(days=2)
        r = self.rng.random()
        if past:
            fate = ("verified" if r < 0.74 else "rejected_then_verified" if r < 0.8 else "awaiting" if r < 0.84
                    else "blocked" if r < 0.88 else "overdue" if r < 0.95 else "cancelled" if r < 0.97 else "on_hold")
            if fate == "awaiting" and due_dt < self.now - timedelta(days=12):
                fate = "verified"
        else:
            fate = "not_started" if r < 0.25 else "in_progress" if r < 0.65 else "blocked" if r < 0.73 else "awaiting"
        if fate == "not_started":
            return
        if fate == "cancelled":
            self.at(assigned + timedelta(days=1))
            work_svc.edit_work(db, mgr, wid, work_schemas.WorkEdit(status="cancelled"))
            return
        self.at(assigned + timedelta(hours=self.rng.uniform(2, 30)))
        work_svc.update_progress(db, me, wid, work_schemas.ProgressIn(status="in_progress", progress=self.rng.choice([10, 20, 30]),
                                                      comment="Started; reviewing current setup."))
        if fate == "on_hold":
            self.at(assigned + timedelta(days=2))
            work_svc.edit_work(db, mgr, wid, work_schemas.WorkEdit(status="on_hold"))
            return
        mid = assigned + (due_dt - assigned) * 0.5
        self.at(mid)
        if fate == "blocked":
            work_svc.update_progress(db, me, wid, work_schemas.ProgressIn(status="blocked", progress=self.rng.choice([40, 50, 60]), blocker=self.rng.choice([
                "Waiting for change-approval board sign-off", "Vendor access not yet granted",
                "Depends on another team's API release", "Test environment is down"])))
            return
        work_svc.update_progress(db, me, wid, work_schemas.ProgressIn(progress=self.rng.choice([50, 60, 70]),
                                                      comment="Main change done; testing in staging."))
        if fate in ("in_progress", "overdue"):
            return
        on_time = self.rng.random() < 0.3 + 0.6 * p.ability
        done = due_dt - timedelta(hours=self.rng.uniform(2, 60)) if on_time else due_dt + timedelta(hours=self.rng.uniform(10, 90))
        done = max(done, mid + timedelta(hours=2))
        self.at(done)
        if self.rng.random() < 0.5:
            work_svc.add_evidence(db, me, wid, work_schemas.EvidenceIn(url=f"https://git.{DEMO_DOMAIN}/{p.dept.lower()}/mr/{self.rng.randint(100, 9999)}",
                                                       note="Merge request with review approvals"))
        work_svc.submit_work(db, me, wid, work_schemas.SubmitIn(comment="Completed; evidence attached."))
        if fate == "awaiting":
            return
        when = done + timedelta(hours=self.rng.uniform(4, 40))
        if fate == "rejected_then_verified":
            self.at(when)
            work_svc.review_work(db, mgr, wid, work_schemas.ReviewIn(decision="rejected", comment="Rollback steps are missing from the runbook."))
            self.at(when + timedelta(hours=20))
            work_svc.submit_work(db, me, wid, work_schemas.SubmitIn(comment="Added rollback steps."))
            when += timedelta(hours=40)
        self.at(when)
        quality = _clamp(round(self.rng.gauss(1.6 + 2.6 * p.ability, 0.8)), 1, 5)
        work_svc.review_work(db, mgr, wid, work_schemas.ReviewIn(decision="verified", quality_rating=quality, comment=self.rng.choice([
            "Clean change with good documentation.", "Works as expected; minor follow-ups noted.",
            "Solid work, delivered with clear evidence.", "Acceptable; please add monitoring next time."])))

    # ------------------------------------------------------------------ goals

    def _months(self) -> list[date]:
        first = self.now.date().replace(day=1)
        return [_month_add(first, -k) for k in range(self.review_months, -1, -1)]

    def simulate_goals(self) -> None:
        db = self.db
        months = self._months()
        for m in months:
            end = date(m.year, m.month, monthrange(m.year, m.month)[1])
            current = m == months[-1]
            for p in self.staff:
                title, target, unit = self.rng.choice(DEPARTMENTS[p.dept]["goals"])
                self.at(_ist(m, 10) + timedelta(days=1))
                g = goal_svc.create_goal(db, self.cu(p.manager_id), goal_schemas.GoalIn(
                    title=f"{title} ({m.strftime('%b %Y')})", goal_type="monthly", user_id=p.user.id,
                    measurement=f"{title} measured at month end", target_value=target, unit=unit,
                    start_date=m, due_date=end))
                self.bump("goals")
                ratio = _clamp(self.rng.gauss(0.35 + 0.6 * p.ability, 0.18), 0.15, 1.15)
                checkpoints = [0.35, 0.7] if not current else [0.35]
                for frac in checkpoints:
                    self.at(_ist(m, 17) + timedelta(days=(end - m).days * frac))
                    goal_svc.goal_progress(db, self.cu(p.user.id), g["id"], goal_schemas.GoalProgressIn(
                        value=round(target * ratio * frac / 0.7 if frac < 0.7 else target * ratio * 0.9, 1),
                        comment="Progress update"))
                if current:
                    continue
                self.at(_ist(end, 16))
                goal_svc.goal_progress(db, self.cu(p.user.id), g["id"], goal_schemas.GoalProgressIn(value=round(target * ratio, 1), comment="Final figure for the month",
                                                                    submit=True))
                self.at(_ist(end, 12) + timedelta(days=2))
                pct = round(min(ratio * 100, 150), 1)
                goal_svc.verify_goal(db, self.cu(p.manager_id), g["id"], goal_schemas.GoalVerifyIn(achievement_pct=pct, status="verified" if pct >= 60 else "missed",
                                                                comment="Checked against the monthly report."))
        # Department-level quarterly goals.
        q_start = months[-1].replace(month=((months[-1].month - 1) // 3) * 3 + 1)
        q_end = _month_add(q_start, 3) - timedelta(days=1)
        for dname, spec in DEPARTMENTS.items():
            head = next(p for p in self.people if p.dept == dname and p.role == "head")
            title, target, unit = spec["goals"][0]
            self.at(_ist(q_start, 10))
            goal_svc.create_goal(db, self.cu(head.manager_id), goal_schemas.GoalIn(title=f"{dname}: {title} (quarter)", goal_type="department",
                                             department_id=self.dept_ids[dname], target_value=target, unit=unit,
                                             start_date=q_start, due_date=q_end))
            self.bump("goals")
        db.commit()

    # ------------------------------------------------------------------ development

    def simulate_development(self) -> None:
        db = self.db
        start_month = _month_add(self.now.date().replace(day=1), -min(3, self.review_months))
        acts_by_type = {1: ("learning", "Structured course: {s} fundamentals"), 2: ("practice", "Guided practice on {s} tasks"),
                        3: ("supervised_work", "Own a {s} change end-to-end with mentor review"),
                        4: ("mentoring", "Mentor a colleague in {s}")}
        for p in self.staff:
            gaps = sorted([r for r in skill_svc.skill_matrix(db, p.user.id) if r["gap"] > 0], key=lambda r: -r["gap"])[:2]
            if not gaps:
                continue
            mgr = self.cu(p.manager_id)
            created = _ist(start_month, 11) + timedelta(days=self.rng.randint(0, 20))
            self.at(created)
            plan = dev_svc.create_plan(db, mgr, dev_schemas.PlanIn(user_id=p.user.id, title=f"Close skill gaps: {', '.join(g['skill'] for g in gaps)}"))
            self.bump("development_plans")
            mentors = [x for x in self.people if x.dept == p.dept and x.role in ("head", "lead") and x is not p] or [self.director]
            for g in gaps:
                cur = g["current_level"] or 1
                for k in range(self.rng.randint(1, 2)):
                    atype, tmpl = acts_by_type[_clamp(cur + k, 1, 4)]
                    due = (created + timedelta(days=self.rng.randint(25, 110))).astimezone(IST).date()
                    self.at(created + timedelta(hours=k + 1))
                    out = dev_svc.add_activity(db, mgr, plan["id"], dev_schemas.ActivityIn(
                        skill_id=g["skill_id"], activity_type=atype, title=tmpl.format(s=g["skill"]),
                        description=f"Raise {g['skill']} from level {cur} towards {g['required_level']}.",
                        current_level=cur, target_level=g["required_level"], mentor_id=self.rng.choice(mentors).user.id,
                        due_date=due, reassessment_date=due + timedelta(days=14),
                        linked_assessment_id=self.assessments.get(f"{p.dept.lower()}_weekly"),
                        milestones=["Agree learning objectives with mentor", "Complete the practical exercise",
                                    "Demonstrate in a real task"]))
                    act = max(out.get("activities") or [{}], key=lambda x: x.get("id", 0)) or None
                    if act:
                        self._progress_activity(act, due, p)
                    self.bump("development_activities")
        db.commit()

    def _progress_activity(self, act: dict, due: date, p: Person) -> None:
        db = self.db
        me = self.cu(p.user.id)
        due_dt = _ist(due, 17)
        ms = [m["id"] for m in act.get("milestones", [])]
        if due_dt < self.now - timedelta(days=3) and self.rng.random() < 0.55 + 0.35 * p.ability:
            for i, mid in enumerate(ms):
                self.at(due_dt - timedelta(days=(len(ms) - i) * 6))
                dev_svc.activity_progress(db, me, act["id"], dev_schemas.ActivityProgressIn(milestone_id=mid, milestone_done=True,
                                                                            progress=int((i + 1) / (len(ms) + 1) * 100)))
            self.at(due_dt - timedelta(days=self.rng.randint(0, 4)))
            dev_svc.activity_progress(db, me, act["id"], dev_schemas.ActivityProgressIn(status="completed",
                                                                        outcome_note="Completed; mentor signed off the practical."))
        elif self.rng.random() < 0.7 and ms:
            self.at(min(due_dt, self.now) - timedelta(days=self.rng.randint(5, 20)))
            dev_svc.activity_progress(db, me, act["id"], dev_schemas.ActivityProgressIn(status="in_progress", milestone_id=ms[0],
                                                                        milestone_done=True, progress=35))

    def skill_progression(self) -> None:
        """Evidence-backed official level increases for a few people with gaps (what the skills screen shows as 'up')."""
        db = self.db
        when = self.now - timedelta(days=self.rng.randint(20, 40))
        for p in self.staff:
            if p.ability < 0.5 or self.rng.random() < 0.4:
                continue
            for row in skill_svc.skill_matrix(db, p.user.id):
                if row["gap"] <= 0 or not row["current_level"]:
                    continue
                new = row["current_level"] + 1
                ev = list(db.scalars(select(SkillEvidence.id).where(
                    SkillEvidence.user_id == p.user.id, SkillEvidence.skill_id == row["skill_id"],
                    SkillEvidence.source_type.in_(["assessment", "work", "development"]),
                    SkillEvidence.at < when).order_by(SkillEvidence.at.desc()).limit(4)))
                if skill_svc.validate_official_change(db, p.user.id, row["skill_id"], new, row["current_level"], ev):
                    continue
                self.at(when + timedelta(hours=self.rng.randint(0, 200)))
                skill_svc.set_rating(db, self.head_of(p).user.id, p.user.id, row["skill_id"], "official", new,
                                     "Consistent assessment results and verified work at the next level", ev)
                self.bump("skill_level_increases")
                break
        db.commit()

    # ------------------------------------------------------------------ monthly reviews

    def simulate_reviews(self) -> None:
        db = self.db
        admin = self.cu(self.director.user.id)
        months = self._months()
        reviewees = [p for p in self.people if p.role not in ("invited", "director")]
        for m in months:
            end = date(m.year, m.month, monthrange(m.year, m.month)[1])
            current = m == months[-1]
            opened = _ist(m, 10) + timedelta(hours=2) if current else _ist(end, 10) + timedelta(days=1)
            if opened > self.now:
                opened = self.now - timedelta(hours=1)
            self.at(opened)
            c = perf.create_cycle(db, admin, perf_schemas.CycleIn(
                name=f"Monthly review - {m.strftime('%B %Y')}", period_month=m.strftime("%Y-%m"), scope="individual",
                user_ids=[p.user.id for p in reviewees if not (current and p.leaves)], start_date=m, end_date=end,
                self_review_deadline=end + timedelta(days=5), manager_review_deadline=end + timedelta(days=10),
                publication_date=end + timedelta(days=15)))
            self.track("cycles", c["id"])
            self.bump("review_cycles")
            # Compress the review calendar when the month ended only days ago (it is never in the future).
            span = (self.now - opened).total_seconds()
            factor = min(1.0, span / timedelta(days=16).total_seconds())
            latest_past = m == months[-2] if len(months) > 1 else False
            reviews = list(db.scalars(select(MonthlyPerformanceReview).where(MonthlyPerformanceReview.cycle_id == c["id"])))
            for rv in reviews:
                p = self.by_id[rv.user_id]
                stage_roll = self.rng.random()
                if current:
                    if span > 3600 * 20 and stage_roll < 0.25:
                        self._self_review(rv, p, opened + timedelta(seconds=span * self.rng.uniform(0.3, 0.9)), m)
                    continue
                d = lambda days: opened + timedelta(days=days * factor)  # noqa: E731
                if self.rng.random() < 0.93:
                    self._self_review(rv, p, d(self.rng.uniform(0.5, 4.5)), m)
                if latest_past and stage_roll < 0.12:
                    continue  # manager review still outstanding
                self._manager_review(rv, p, d(self.rng.uniform(5, 9)))
                if latest_past and stage_roll < 0.25:
                    continue  # waiting for approval
                self._approve(rv, p, d(self.rng.uniform(9.5, 12)))
                if latest_past and stage_roll < 0.32:
                    continue  # approved, not yet published
                reviewer = self.cu(self.head_of(p).user.id)
                self.at(d(self.rng.uniform(12.5, 15)))
                perf.publish(db, reviewer, rv.id)
                if self.rng.random() < 0.7:
                    self.at(d(15.5))
                    perf.acknowledge(db, self.cu(p.user.id), rv.id)
            if not current:
                self.bump("reviews_closed_months")
        db.commit()

    def _self_review(self, rv, p: Person, when: datetime, m: date) -> None:
        db = self.db
        self.at(when)
        ratings = {}
        for sid in p.skills:
            esp = db.scalar(select(EmployeeSkillProfile).where(EmployeeSkillProfile.user_id == p.user.id,
                                                               EmployeeSkillProfile.skill_id == sid))
            base = (esp.current_level if esp and esp.current_level else 3)
            ratings[str(sid)] = _clamp(base + self.rng.choice([0, 0, 1]), 1, 5)
        perf.self_review(db, self.cu(p.user.id), rv.id, perf_schemas.SelfReviewIn(
            skill_ratings=ratings, submit=True,
            achievements=self.rng.choice(["Closed all assigned work on time and documented the runbooks.",
                                          "Automated a repetitive manual task that saved the team several hours.",
                                          "Handled two escalations end-to-end with positive customer feedback.",
                                          "Delivered the planned project milestone for the month."]),
            improvement_areas=self.rng.choice(["Want to get deeper hands-on practice in my weakest required skill.",
                                               "Estimate tasks more accurately to avoid late deliveries.",
                                               "Write clearer evidence when submitting work."]),
            comments=f"Self-review for {m.strftime('%B %Y')}."))

    def _manager_review(self, rv, p: Person, when: datetime) -> None:
        db = self.db
        self.at(when)
        db.refresh(rv)
        scores, notes = {}, {}
        work = (rv.system_components or {}).get("work", {}).get("score")
        if work is not None and self.rng.random() < 0.15:
            scores["work"] = _clamp(round(work + self.rng.choice([-8, -5, 5, 8]), 1), 0, 100)
            notes["work"] = "Adjusted for an urgent incident handled outside the tracked tasks."
        ratings = {}
        for sid in p.skills:
            esp = db.scalar(select(EmployeeSkillProfile).where(EmployeeSkillProfile.user_id == p.user.id,
                                                               EmployeeSkillProfile.skill_id == sid))
            if esp and esp.current_level:
                ratings[str(sid)] = _clamp(esp.current_level + self.rng.choice([0, 0, 0, 0, 1, -1]), 1, 5)
        reviewer = self.cu(self.head_of(p).user.id)
        rating = rv.calculated_rating or 3
        feedback = {1: "Significant gaps in delivery this month; we will agree a focused improvement plan.",
                    2: "Some targets were missed; let's focus on timely delivery and the skill gaps identified.",
                    3: "Solid, reliable month. Keep up the consistent delivery.",
                    4: "Strong month: high-quality work delivered ahead of schedule.",
                    5: "Outstanding month; a role model for the team."}[rating]
        perf.manager_review(db, reviewer, rv.id, perf_schemas.ManagerReviewIn(
            component_scores=scores, component_notes=notes, skill_ratings=ratings, proposed_rating=rating,
            rating_justification="In line with the calculated evidence.", feedback=feedback,
            development_recommendations="Continue the agreed development plan activities." if rating <= 3 else None,
            submit=True))

    def _approve(self, rv, p: Person, when: datetime) -> None:
        db = self.db
        self.at(when)
        db.refresh(rv)
        perf.refresh_review(db, rv)  # approve() recalculates too; read the same figure it will use
        calc = rv.calculated_rating
        final, why = (calc, None) if calc else (3, "No measurable component this month; rated on manager observation.")
        if calc and self.rng.random() < 0.1:
            final = _clamp(calc + self.rng.choice([-1, 1]), 1, 5)
            why = "Calibrated in the department review meeting against peers."
        perf.approve(db, self.cu(self.head_of(p).user.id), rv.id, perf_schemas.ApproveIn(final_rating=final, justification=why))

    # ------------------------------------------------------------------ work modules

    def build_work_modules(self) -> None:
        """About 20 people get two work modules each, created by their department head (topics from their department),
        questions are generated with the template generator (most approved, some left as drafts) and a module
        assessment with unique per-person papers is open now for a few of them."""
        db = self.db
        people = self._module_people()
        if not people:
            return
        used: dict[str, int] = {}
        owners: list[tuple[Person, list[int]]] = []
        for i, p in enumerate(people):
            specs = MODULE_SPECS[p.dept]
            mine = []
            for k in range(2):
                name, topics, skill = specs[(2 * used.get(p.dept, 0) + k) % len(specs)]
                rnd = (2 * used.get(p.dept, 0) + k) // len(specs)
                if rnd:
                    name = f"{name} ({['East', 'West', 'North', 'South'][(rnd - 1) % 4]} region)"
                self.at(self.now - timedelta(days=12, hours=self.rng.randint(0, 48)))
                # Modules are administrator-controlled: the department head creates it for the employee.
                approver = self.cu(self.head_of(p).user.id)
                m = lm_svc.create_module(db, approver, lm_schemas.ModuleIn(
                    name=name, topics=topics, skill_id=self.skill_ids.get(skill), user_id=p.user.id,
                    description=f"{name}: part of {p.user.full_name.split()[0]}'s day-to-day work in {p.dept}."))
                self.track("work_modules", m["id"])
                self.at(self.now - timedelta(days=10, hours=self.rng.randint(0, 24)))
                module = db.get(WorkModule, m["id"])
                out = qgen.generate(db, module, 6, None, publish=False, actor_id=approver.id, use_ai=False)
                db.commit()
                ids = [q["id"] for q in out["questions"]]
                self.track("questions", *ids)
                keep_drafts = 2 if i % 3 == 0 else 0  # some modules keep drafts waiting for review
                self.at(self.now - timedelta(days=9, hours=self.rng.randint(0, 24)))
                if ids[:len(ids) - keep_drafts]:
                    lm_svc.approve_questions(db, approver, m["id"],
                                             lm_schemas.ApproveQuestionsIn(question_ids=ids[:len(ids) - keep_drafts]))
                self.bump("work_modules")
                self.bump("module_questions", len(ids))
                mine.append(m["id"])
            used[p.dept] = used.get(p.dept, 0) + 1
            owners.append((p, mine))
        # A one-off module assessment that opened an hour ago and stays open for three days, for a few people.
        takers = [p.user.id for p, _ in owners[:4]]
        self.at(self.now - timedelta(minutes=5))
        opens = (self.now - timedelta(hours=1)).replace(second=0, microsecond=0)
        out = lm_svc.module_assessment(db, self.cu(self.director.user.id), lm_schemas.ModuleAssessmentIn(
            name="Work Module Check-in", user_ids=takers, per_person=3, duration_minutes=15, opens_at=opens,
            window_minutes=3 * 24 * 60))
        self.track("assessments", out["assessment_id"])
        self.assessments["module_check"] = out["assessment_id"]
        db.commit()

    def _module_people(self) -> list[Person]:
        """Up to ~20 (scaled) active department members, spread evenly over the departments."""
        by_dept: dict[str, list[Person]] = {}
        for p in self.staff:
            if not p.leaves and p.dept in MODULE_SPECS:
                by_dept.setdefault(p.dept, []).append(p)
        want = max(4, round(20 * min(1.0, self.scale * 1.5)))
        out: list[Person] = []
        while len(out) < want and any(by_dept.values()):
            for d in list(by_dept):
                if by_dept[d] and len(out) < want:
                    out.append(by_dept[d].pop(0))
        return out

    # ------------------------------------------------------------------ finishing

    def finish(self) -> None:
        db = self.db
        demo_users = [p.user.id for p in self.people]
        # Notifications older than a few days have mostly been read.
        for n in db.scalars(select(Notification).where(Notification.user_id.in_(demo_users),
                                                       Notification.at < self.now - timedelta(days=3))):
            if self.rng.random() < 0.8:
                n.read_at = clock.aware(n.at) + timedelta(minutes=self.rng.randint(5, 2880))
        # Demo addresses are not deliverable: nothing queued for them may ever reach the SMTP worker. A handful of
        # recent jobs is shown as delivered, one as failed; everything else is cancelled.
        jobs = list(db.scalars(select(EmailNotificationJob).where(EmailNotificationJob.user_id.in_(demo_users))
                               .order_by(EmailNotificationJob.send_after.desc())))
        sent_jobs = [j for j in jobs if clock.aware(j.send_after) <= self.now][:12]
        for j in jobs:
            j.status, j.last_error = "cancelled", "Demo data: demo addresses are never e-mailed"
        for j in sent_jobs[1:]:
            j.status, j.attempts, j.last_error = "sent", 1, None
            j.sent_at = clock.aware(j.send_after) + timedelta(seconds=self.rng.randint(3, 40))
            db.add(EmailDeliveryLog(job_id=j.id, attempt_no=1, success=True, at=j.sent_at))
        if sent_jobs:
            j = sent_jobs[0]
            j.status, j.attempts = "failed", j.max_attempts
            j.last_error = "550 5.1.1 Recipient address rejected: mailbox unavailable"
            for k in range(j.max_attempts):
                db.add(EmailDeliveryLog(job_id=j.id, attempt_no=k + 1, success=False, error=j.last_error,
                                        at=clock.aware(j.send_after) + timedelta(minutes=2 ** k)))
        # The leaver: deactivated a few days ago, history kept.
        for p in self.people:
            if p.leaves:
                self.at(self.now - timedelta(days=3))
                p.user.status = "inactive"
                p.user.token_version += 1
                db.execute(update(AssessmentAssignment).where(
                    AssessmentAssignment.user_id == p.user.id, AssessmentAssignment.status == "assigned",
                    AssessmentAssignment.instance_id.in_(select(AssessmentInstance.id).where(
                        AssessmentInstance.opens_at > clock.now()))).values(status="cancelled"))
                audit(db, self.director.user.id, "employee.deactivate", "user", p.user.id,
                      old={"status": "active"}, new={"status": "inactive"})
        db.commit()
        # Back to real time: generate upcoming sessions and close anything that has ended.
        clock.set_now(self.now)
        for s in self._schedules():
            scheduler.generate_for_schedule(db, s)
        scheduler.close_finished_instances(db)
        # Newly queued e-mails (upcoming sessions) for demo users must not be sent either.
        db.execute(update(EmailNotificationJob).where(EmailNotificationJob.user_id.in_(demo_users),
                                                      EmailNotificationJob.status == "queued")
                   .values(status="cancelled", last_error="Demo data: demo addresses are never e-mailed"))
        db.commit()


# =========================================================================== status / counts / reset

def _demo_user_ids(db: Session, with_profile: bool = False):
    q = select(User.id).where(User.email.like(f"%@{DEMO_DOMAIN}"))
    if with_profile:
        q = q.where(User.id.in_(select(EmployeeProfile.user_id)))
    return q


def demo_manifest(db: Session) -> dict | None:
    s = db.scalar(select(SystemSetting).where(SystemSetting.key == MARKER_KEY))
    return dict(s.value) if s and s.value else None


def demo_exists(db: Session) -> bool:
    return bool(demo_manifest(db)) or bool(db.scalar(_demo_user_ids(db, with_profile=True).limit(1)))


def demo_counts(db: Session) -> dict:
    man = demo_manifest(db) or {}
    ids = man.get("ids", {})
    users = _demo_user_ids(db, with_profile=True)
    a_ids = ids.get("assessments", [])
    inst = select(AssessmentInstance.id).where(AssessmentInstance.assessment_id.in_(a_ids))
    att = select(Attempt.id).where(Attempt.instance_id.in_(inst))
    cyc = ids.get("cycles", [])

    def n(model, *where) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    return {
        "departments": len(ids.get("departments", [])) + len(man.get("reused", {}).get("departments", {})),
        "designations": len(ids.get("designations", [])),
        "skills": len(ids.get("skills", [])),
        "employees": n(User, User.id.in_(users)),
        "employees_active": n(User, User.id.in_(users), User.status == "active"),
        "questions": len(ids.get("questions", [])),
        "assessments": len(a_ids),
        "instances": n(AssessmentInstance, AssessmentInstance.id.in_(inst)),
        "instances_upcoming": n(AssessmentInstance, AssessmentInstance.id.in_(inst), AssessmentInstance.opens_at > clock.now()),
        "assignments": n(AssessmentAssignment, AssessmentAssignment.instance_id.in_(inst)),
        "missed": n(AssessmentAssignment, AssessmentAssignment.instance_id.in_(inst), AssessmentAssignment.status == "missed"),
        "attempts": n(Attempt, Attempt.id.in_(att)),
        "results": n(EvaluationResult, EvaluationResult.attempt_id.in_(att)),
        "passed": n(EvaluationResult, EvaluationResult.attempt_id.in_(att), EvaluationResult.passed.is_(True)),
        "auto_submitted": n(Attempt, Attempt.id.in_(att), Attempt.submit_reason.in_(["time_expired", "window_closed"])),
        "violation_submitted": n(Attempt, Attempt.id.in_(att), Attempt.submit_reason == "violation"),
        "unique_allocations": n(QuestionAllocation, QuestionAllocation.instance_id.in_(inst)),
        "proctoring_events": n(ProctoringEvent, ProctoringEvent.attempt_id.in_(att)),
        "review_queue": n(ReviewQueueItem, ReviewQueueItem.attempt_id.in_(att)),
        "review_queue_open": n(ReviewQueueItem, ReviewQueueItem.attempt_id.in_(att), ReviewQueueItem.status == "open"),
        "work_items": n(WorkItem, WorkItem.assignee_id.in_(users)),
        "work_verified": n(WorkItem, WorkItem.assignee_id.in_(users), WorkItem.status == "verified"),
        "goals": n(EmployeeGoal, or_(EmployeeGoal.user_id.in_(users), EmployeeGoal.department_id.in_(ids.get("departments", [-1])))),
        "projects": len(ids.get("projects", [])),
        "review_cycles": len(cyc),
        "monthly_reviews": n(MonthlyPerformanceReview, MonthlyPerformanceReview.cycle_id.in_(cyc)),
        "reviews_published": n(MonthlyPerformanceReview, MonthlyPerformanceReview.cycle_id.in_(cyc),
                               MonthlyPerformanceReview.status == "published"),
        "development_plans": n(DevelopmentPlan, DevelopmentPlan.user_id.in_(users)),
        "work_modules": n(WorkModule, WorkModule.user_id.in_(users)),
        "work_modules_active": n(WorkModule, WorkModule.user_id.in_(users), WorkModule.status == "active"),
        "module_questions": n(Question, Question.module_id.in_(select(WorkModule.id).where(WorkModule.user_id.in_(users)))),
        "module_questions_draft": n(Question, Question.status == "draft", Question.module_id.in_(
            select(WorkModule.id).where(WorkModule.user_id.in_(users)))),
        "development_activities": n(DevelopmentActivity, DevelopmentActivity.plan_id.in_(
            select(DevelopmentPlan.id).where(DevelopmentPlan.user_id.in_(users)))),
        "skill_ratings": n(SkillRatingHistory, SkillRatingHistory.user_id.in_(users)),
        "skill_evidence": n(SkillEvidence, SkillEvidence.user_id.in_(users)),
        "notifications": n(Notification, Notification.user_id.in_(users)),
        "email_jobs": n(EmailNotificationJob, EmailNotificationJob.user_id.in_(users)),
        "email_sent": n(EmailNotificationJob, EmailNotificationJob.user_id.in_(users), EmailNotificationJob.status == "sent"),
        "email_failed": n(EmailNotificationJob, EmailNotificationJob.user_id.in_(users), EmailNotificationJob.status == "failed"),
        "audit_rows": n(AuditLog, AuditLog.actor_id.in_(users)),
    }


def reset_demo(db: Session, out=print) -> dict:
    """Remove only what the demo loader created. Returns {table: rows removed}."""
    man = demo_manifest(db) or {}
    ids = {k: list(v) for k, v in (man.get("ids") or {}).items()}
    U = select(User.id).where(User.email.like(f"%@{DEMO_DOMAIN}"))
    A = ids.get("assessments", []) or [-1]
    Q = ids.get("questions", []) or [-1]
    C = ids.get("cycles", []) or [-1]
    INST = select(AssessmentInstance.id).where(AssessmentInstance.assessment_id.in_(A))
    ATT = select(Attempt.id).where(or_(Attempt.instance_id.in_(INST), Attempt.user_id.in_(U)))
    removed: dict[str, int] = {}

    def rm(model, *where) -> None:
        res = db.execute(delete(model).where(*where).execution_options(synchronize_session=False))
        if res.rowcount:
            removed[model.__tablename__] = removed.get(model.__tablename__, 0) + res.rowcount

    # Examinations
    RQ = select(ReviewQueueItem.id).where(ReviewQueueItem.attempt_id.in_(ATT))
    rm(ReviewDecision, ReviewDecision.queue_item_id.in_(RQ))
    rm(ReviewQueueItem, ReviewQueueItem.id.in_(RQ))
    rm(ProctoringSnapshot, ProctoringSnapshot.attempt_id.in_(ATT))
    rm(ProctoringRecording, ProctoringRecording.attempt_id.in_(ATT))
    rm(ProctoringEvent, ProctoringEvent.attempt_id.in_(ATT))
    rm(ProctoringSession, or_(ProctoringSession.instance_id.in_(INST), ProctoringSession.user_id.in_(U)))
    rm(EvaluationResult, EvaluationResult.attempt_id.in_(ATT))
    rm(AttemptEvent, AttemptEvent.attempt_id.in_(ATT))
    rm(AttemptAnswerHistory, AttemptAnswerHistory.attempt_id.in_(ATT))
    rm(AttemptAnswer, AttemptAnswer.attempt_id.in_(ATT))
    rm(AttemptQuestionOption, AttemptQuestionOption.attempt_question_id.in_(
        select(AttemptQuestion.id).where(AttemptQuestion.attempt_id.in_(ATT))))
    rm(AttemptQuestion, AttemptQuestion.attempt_id.in_(ATT))
    rm(QuestionAllocation, or_(QuestionAllocation.instance_id.in_(INST), QuestionAllocation.user_id.in_(U)))
    # Attempt ids must be materialised before the attempts go (the subquery would otherwise be empty).
    rm(Attempt, Attempt.id.in_(list(db.scalars(ATT))))
    rm(AssessmentAssignment, or_(AssessmentAssignment.instance_id.in_(INST), AssessmentAssignment.user_id.in_(U)))
    rm(AssessmentInstance, AssessmentInstance.assessment_id.in_(A))
    rm(AssessmentSchedule, AssessmentSchedule.assessment_id.in_(A))
    db.execute(update(DevelopmentActivity).where(DevelopmentActivity.linked_assessment_id.in_(A))
               .values(linked_assessment_id=None))  # real plans may link a demo assessment
    # Development (before reviews: plans may reference a review)
    PL = select(DevelopmentPlan.id).where(DevelopmentPlan.user_id.in_(U))
    ACT = select(DevelopmentActivity.id).where(DevelopmentActivity.plan_id.in_(PL))
    rm(DevelopmentMilestone, DevelopmentMilestone.activity_id.in_(ACT))
    rm(DevelopmentActivity, DevelopmentActivity.id.in_(list(db.scalars(ACT))))
    rm(DevelopmentPlan, DevelopmentPlan.user_id.in_(U))
    rm(AssessmentVersion, AssessmentVersion.assessment_id.in_(A))
    rm(Assessment, Assessment.id.in_(A))
    # Performance
    RV = select(MonthlyPerformanceReview.id).where(or_(MonthlyPerformanceReview.cycle_id.in_(C),
                                                       MonthlyPerformanceReview.user_id.in_(U)))
    for model in (EmployeeSelfReview, ManagerReview, ReviewRatingDetail, PerformanceReviewComment):
        rm(model, model.review_id.in_(RV))
    rm(PerformanceDispute, PerformanceDispute.review_id.in_(RV))
    rm(PerformanceRatingHistory, PerformanceRatingHistory.review_id.in_(RV))
    rm(MonthlyPerformanceReview, MonthlyPerformanceReview.id.in_(list(db.scalars(RV))))
    rm(PerformanceReviewCycle, PerformanceReviewCycle.id.in_(C))
    # Work and goals
    W = select(WorkItem.id).where(WorkItem.assignee_id.in_(U))
    for model in (WorkItemUpdate, WorkItemEvidence, WorkItemReview):
        rm(model, model.work_item_id.in_(W))
    rm(WorkItem, WorkItem.id.in_(list(db.scalars(W))))
    D_ = ids.get("departments", []) or [-1]
    G = select(EmployeeGoal.id).where(or_(EmployeeGoal.user_id.in_(U), EmployeeGoal.department_id.in_(D_)))
    rm(GoalUpdate, GoalUpdate.goal_id.in_(G))
    rm(EmployeeGoal, EmployeeGoal.id.in_(list(db.scalars(G))))
    rm(Project, Project.id.in_(ids.get("projects", []) or [-1]))
    # Skills
    rm(SkillEvidence, SkillEvidence.user_id.in_(U))
    rm(SkillRatingHistory, SkillRatingHistory.user_id.in_(U))
    rm(EmployeeSkillProfile, EmployeeSkillProfile.user_id.in_(U))
    # Questions (keep, archived, any that real assessments have served since)
    used = (set(db.scalars(select(AttemptQuestion.question_id).where(AttemptQuestion.question_id.in_(Q))))
            | set(db.scalars(select(QuestionAllocation.question_id).where(QuestionAllocation.question_id.in_(Q))))
            | set(db.scalars(select(ReviewQueueItem.question_id).where(ReviewQueueItem.question_id.in_(Q)))))
    free = [q for q in Q if q not in used]
    rm(QuestionOption, QuestionOption.question_id.in_(free or [-1]))
    rm(Question, Question.id.in_(free or [-1]))
    if used:
        db.execute(update(Question).where(Question.id.in_(used)).values(status="archived"))
    # Work modules (questions kept above lose their module link before the modules go)
    WM = select(WorkModule.id).where(or_(WorkModule.user_id.in_(U),
                                         WorkModule.id.in_(ids.get("work_modules", []) or [-1])))
    wm_ids = list(db.scalars(WM))
    if wm_ids:
        db.execute(update(Question).where(Question.module_id.in_(wm_ids)).values(module_id=None))
    rm(WorkModule, WorkModule.id.in_(wm_ids or [-1]))
    # Comms
    rm(EmailDeliveryLog, EmailDeliveryLog.job_id.in_(select(EmailNotificationJob.id).where(EmailNotificationJob.user_id.in_(U))))
    rm(EmailNotificationJob, EmailNotificationJob.user_id.in_(U))
    rm(Notification, Notification.user_id.in_(U))
    # Organisation reference data created by the demo
    rm(DesignationCompetency, DesignationCompetency.id.in_(ids.get("designation_competencies", []) or [-1]))
    rm(DepartmentCompetency, DepartmentCompetency.id.in_(ids.get("department_competencies", []) or [-1]))
    rm(DesignationDepartment, DesignationDepartment.id.in_(ids.get("designation_departments", []) or [-1]))
    rm(PerformanceRatingWeights, PerformanceRatingWeights.id.in_(ids.get("rating_weights", []) or [-1]))
    rm(QuestionCategory, QuestionCategory.id.in_(ids.get("question_categories", []) or [-1]))
    # People
    rm(DepartmentMembership, DepartmentMembership.user_id.in_(U))
    rm(EmployeeInvitation, EmployeeInvitation.user_id.in_(U))
    rm(RegistrationRequest, RegistrationRequest.user_id.in_(U))
    rm(UserRole, UserRole.user_id.in_(U))
    for dept_id, prev in (man.get("reused", {}).get("departments") or {}).items():
        dept = db.get(Department, int(dept_id))
        if dept:
            dept.head_user_id, dept.manager_user_id = prev.get("head_user_id"), prev.get("manager_user_id")
    db.execute(update(Department).where(Department.head_user_id.in_(U)).values(head_user_id=None))
    db.execute(update(Department).where(Department.manager_user_id.in_(U)).values(manager_user_id=None))
    db.execute(update(EmployeeProfile).where(EmployeeProfile.manager_id.in_(U), EmployeeProfile.user_id.notin_(U))
               .values(manager_id=None))
    rm(EmployeeProfile, EmployeeProfile.user_id.in_(U))
    rm(DepartmentHistory, DepartmentHistory.department_id.in_(D_))
    db.flush()

    def rm_each(model, row_ids, on_fail=None) -> list[int]:
        """Delete row by row; a row that real data still references is kept (and optionally deactivated)."""
        kept = []
        for rid in row_ids:
            try:
                with db.begin_nested():
                    n = db.execute(delete(model).where(model.id == rid).execution_options(synchronize_session=False)).rowcount
                if n:
                    removed[model.__tablename__] = removed.get(model.__tablename__, 0) + n
            except IntegrityError:
                kept.append(rid)
                if on_fail:
                    on_fail(rid)
        return kept

    def deactivate(model):
        return lambda rid: db.execute(update(model).where(model.id == rid).values(is_active=False))

    rm_each(Department, ids.get("departments", []), deactivate(Department))
    rm_each(Designation, ids.get("designations", []), deactivate(Designation))
    rm_each(Skill, ids.get("skills", []), deactivate(Skill))
    in_use = set(db.scalars(select(Skill.category_id).where(Skill.category_id.is_not(None))))
    rm_each(SkillCategory, [c for c in ids.get("skill_categories", []) if c not in in_use])
    # Users: the audit log is append-only, so accounts it references are anonymised and deactivated instead.
    audited = set(db.scalars(select(AuditLog.actor_id).where(AuditLog.actor_id.in_(U)).distinct()))
    audited |= set(rm_each(User, [u for u in db.scalars(U) if u not in audited]))
    retired = 0
    for uid in sorted(audited):
        u = db.get(User, uid)
        if u.full_name != "Removed demo user":
            u.email = f"removed-{uid}-{secrets.token_hex(4)}@{DEMO_DOMAIN}"
            u.full_name, u.password_hash, u.status = "Removed demo user", None, "inactive"
            u.token_version += 1
            retired += 1
    if retired:
        removed["users_anonymised"] = retired
    rm(SystemSetting, SystemSetting.key == MARKER_KEY)
    db.commit()
    return removed


def resolve_password(explicit: str | None = None, out=print) -> str:
    pw = explicit or os.environ.get("DEMO_PASSWORD") or ""
    if pw:
        try:
            validate_password_strength(pw)
        except HTTPException as e:
            raise ValueError(f"DEMO_PASSWORD is too weak: {e.detail}") from None
        return pw
    pw = secrets.token_urlsafe(12).replace("-", "x").replace("_", "y") + "A7"
    out("DEMO_PASSWORD is not set; generated a password for every demo account.")
    out(f"  Demo password (shown only now, not stored anywhere): {pw}")
    return pw


def load_demo(db: Session, scale: float = 1.0, *, history_days: int = 91, review_months: int = 5,
              seed: int | None = None, password: str | None = None, reset: bool = False, out=print) -> dict:
    """Load the full demo organisation. Raises DemoDataExists unless `reset` is given."""
    bootstrap(db)
    if demo_exists(db):
        if not reset:
            man = demo_manifest(db) or {}
            raise DemoDataExists(
                f"Demo data already exists (loaded {man.get('loaded_at', 'earlier')}, status {man.get('status', 'unknown')}). "
                "Re-run with --reset-demo to remove it and load a fresh copy.")
        out("Removing existing demo data ...")
        removed = reset_demo(db, out=out)
        out(f"  removed {sum(v for k, v in removed.items() if k != 'users_anonymised')} rows"
            + (f", anonymised {removed['users_anonymised']} audited demo accounts" if removed.get("users_anonymised") else ""))
    pw = resolve_password(password, out=out)
    previous = clock._override
    loader = DemoLoader(db, scale=scale, history_days=history_days, review_months=review_months, seed=seed,
                        password=pw, out=out)
    try:
        return loader.run()
    finally:
        clock.set_now(previous)
