"""
AI Kinz Image Studio (Phase 2).

  operations.py  allow-listed operation registry: parameter schemas + real availability
  analysis.py    image measurements and findings (no edit decisions)
  plan.py        EditPlan format and strict validator
  planner.py     rule-based recommendations: findings → EditPlan
  engine.py      operation implementations (pixels)
  pipeline.py    runs a validated plan on a file (jobs and previews)
  jobs.py        image.edit / image.export job types for the Phase 1 runner
"""
