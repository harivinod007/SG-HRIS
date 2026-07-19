"""Performance service: cycle window checks, goal weightage validation, the review
state-transition guard, and department ranking with a rating distribution histogram.

No FastAPI imports here (docs/CONTRACT.md's model -> schema -> service -> router
layering): every function returns plain data or booleans, and the router translates
that into the appropriate HTTP status and message.
"""

from collections import Counter
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.performance import (
    ALLOWED_REVIEW_TRANSITIONS,
    RATING_LABELS,
    DepartmentRanking,
    Goal,
    PerformanceCycle,
    Review,
)


def cycle_is_open(cycle: PerformanceCycle, on_date: date | None = None) -> bool:
    """Return whether a cycle's submission window is currently open.

    Args:
        cycle: The performance cycle.
        on_date: The reference date; defaults to today.

    Returns:
        True when ``cycle.is_open`` and the reference date falls within
        ``[opens_on, closes_on]``.
    """
    reference = on_date or date.today()
    return bool(cycle.is_open) and cycle.opens_on <= reference <= cycle.closes_on


def total_goal_weightage(
    db: Session, employee_id: int, performance_cycle_id: int
) -> Decimal:
    """Sum an employee's goal weightages for one cycle.

    Args:
        db: The active database session.
        employee_id: The employee.
        performance_cycle_id: The cycle.

    Returns:
        The summed weightage across all goals set for the employee in the cycle; zero
        when none are set.
    """
    goals = db.scalars(
        select(Goal).where(
            Goal.employee_id == employee_id,
            Goal.performance_cycle_id == performance_cycle_id,
        )
    ).all()
    total = Decimal("0")
    for goal in goals:
        total += Decimal(goal.weightage)
    return total


def next_states(current_state: str) -> list[str]:
    """Return the legal next states for a review state.

    Args:
        current_state: The review's current state.

    Returns:
        The states it may legally transition to; empty when terminal or unrecognised.
    """
    return ALLOWED_REVIEW_TRANSITIONS.get(current_state, [])


def is_legal_transition(current_state: str, to_state: str) -> bool:
    """Return whether a proposed state transition is permitted.

    Args:
        current_state: The review's current state.
        to_state: The proposed new state.

    Returns:
        True when ``to_state`` appears in :data:`ALLOWED_REVIEW_TRANSITIONS` for
        ``current_state``.
    """
    return to_state in next_states(current_state)


def rating_label(rating: int | None) -> str | None:
    """Return the display label for a numeric rating.

    Args:
        rating: A rating from 1-5, or None.

    Returns:
        The label from :data:`app.models.performance.RATING_LABELS`, or None when
        ``rating`` is None or outside the labelled range.
    """
    if rating is None:
        return None
    return RATING_LABELS.get(rating)


def rank_department(
    db: Session, department_id: int, performance_cycle_id: int
) -> tuple[list[Review], dict[int, int]]:
    """Rank a department's finalised, rated reviews for a cycle.

    Args:
        db: The active database session.
        department_id: The department to rank.
        performance_cycle_id: The cycle to rank within.

    Returns:
        A tuple of (reviews ordered best-to-worst by final rating, a
        ``{rating: count}`` distribution histogram). Both are empty — never an error —
        when no employee in the department has a rated review for the cycle.
    """
    reviews = list(
        db.scalars(
            select(Review)
            .join(Employee, Review.employee_id == Employee.id)
            .where(
                Employee.department_id == department_id,
                Review.performance_cycle_id == performance_cycle_id,
                Review.final_rating.is_not(None),
            )
            .order_by(Review.final_rating.desc())
        )
    )
    distribution = dict(Counter(review.final_rating for review in reviews))
    return reviews, distribution


def persist_rankings(
    db: Session, department_id: int, performance_cycle_id: int, reviews: list[Review]
) -> list[DepartmentRanking]:
    """Materialise :class:`DepartmentRanking` rows for a ranked review list.

    Replaces any prior ranking for the same department and cycle.

    Args:
        db: The active database session.
        department_id: The department being ranked.
        performance_cycle_id: The cycle being ranked.
        reviews: Reviews already ordered best-to-worst.

    Returns:
        The created ranking rows, in the same order as ``reviews``.
    """
    db.execute(
        delete(DepartmentRanking).where(
            DepartmentRanking.department_id == department_id,
            DepartmentRanking.performance_cycle_id == performance_cycle_id,
        )
    )
    rankings = []
    for position, review in enumerate(reviews, start=1):
        ranking = DepartmentRanking(
            department_id=department_id,
            performance_cycle_id=performance_cycle_id,
            employee_id=review.employee_id,
            rank_position=position,
            final_rating=review.final_rating,
        )
        db.add(ranking)
        rankings.append(ranking)
    db.flush()
    return rankings
