"""Mounts every feature router under /api.

Order matters only where two routes could match the same URL; none of the feature routers overlap (literal segments
such as /employees/options or /questions/duplicates are declared before the parameterised route in their own
router), so the order below simply follows the product's navigation.
"""
from fastapi import APIRouter

from ..modules.assessment_rules.router import router as assessment_rules
from ..modules.assessments.router import router as assessments
from ..modules.auth.router import router as auth
from ..modules.campaigns.router import router as campaigns
from ..modules.departments.router import router as departments
from ..modules.development.router import router as development
from ..modules.employees.router import router as employees
from ..modules.evaluation.router import router as evaluation
from ..modules.examinations.router import router as examinations
from ..modules.exam_campaigns.router import router as exam_campaigns
from ..modules.expertise.router import router as expertise
from ..modules.recruitment.router import candidate_router
from ..modules.recruitment.router import router as recruitment
from ..modules.goals.router import router as goals
from ..modules.integrity.router import router as integrity
from ..modules.learning_modules.router import router as learning_modules
from ..modules.module_exams.router import router as module_exams
from ..modules.notifications.router import router as notifications
from ..modules.onboarding.router import router as onboarding
from ..modules.organization.router import router as organization
from ..modules.performance.router import router as performance
from ..modules.proctoring.router import router as proctoring
from ..modules.question_allocation.router import router as question_allocation
from ..modules.question_generation.router import router as question_generation
from ..modules.questions.router import router as questions
from ..modules.reports.router import router as reports
from ..modules.skills.router import router as skills
from ..modules.system.router import router as system
from ..modules.work.router import router as work

api_router = APIRouter(prefix="/api")

for r in (auth, organization, departments, expertise, recruitment, candidate_router, campaigns, exam_campaigns, onboarding, assessment_rules,
          employees, skills, work, goals, questions, question_generation,
          learning_modules, module_exams, assessments, question_allocation, examinations, proctoring, evaluation, performance,
          development, notifications, system, reports, integrity):
    api_router.include_router(r)
