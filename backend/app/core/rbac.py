"""Pre-retrieval Role-Based Access Control (RBAC) SQL filters and permission checks.

All retrieval paths MUST compose `build_document_access_filter(user)` directly into
the SQL WHERE clause before vector similarity or lexical scoring executes.
"""

from sqlalchemy import and_, or_
from sqlalchemy.sql.elements import ColumnElement

from app.models.document import Document
from app.models.user import DepartmentEnum, RoleEnum, SensitivityEnum, User


def role_value(user: User) -> str:
    """Return string role value for a user."""
    return user.role.value if isinstance(user.role, RoleEnum) else str(user.role)


def dept_value(user: User) -> str:
    """Return string department value for a user."""
    return user.department.value if isinstance(user.department, DepartmentEnum) else str(user.department)


def build_document_access_filter(user: User) -> ColumnElement[bool]:
    """Build a SQLAlchemy WHERE predicate enforcing document RBAC BEFORE retrieval.

    Policy matrix:
    - Admin: full access to all documents.
    - Guest: ONLY Public documents that explicitly include 'Guest' in allowed_roles.
    - Employee: owner OR (role in allowed_roles AND (Public/Internal OR (Confidential & same dept))).
    - Manager: owner OR (role in allowed_roles AND (Public/Internal/Confidential OR (Restricted & same dept))).
    """
    r = role_value(user)
    d = user.department if isinstance(user.department, DepartmentEnum) else DepartmentEnum(str(user.department))

    if r == RoleEnum.ADMIN.value:
        return Document.id.isnot(None)  # Unrestricted for Admin

    if r == RoleEnum.GUEST.value:
        return and_(
            Document.allowed_roles.any(RoleEnum.GUEST.value),
            Document.sensitivity == SensitivityEnum.PUBLIC,
        )

    if r == RoleEnum.EMPLOYEE.value:
        return or_(
            Document.owner_id == user.id,
            and_(
                Document.allowed_roles.any(RoleEnum.EMPLOYEE.value),
                or_(
                    Document.sensitivity.in_([SensitivityEnum.PUBLIC, SensitivityEnum.INTERNAL]),
                    and_(
                        Document.sensitivity == SensitivityEnum.CONFIDENTIAL,
                        Document.department == d,
                    ),
                ),
            ),
        )

    # Manager
    return or_(
        Document.owner_id == user.id,
        and_(
            Document.allowed_roles.any(RoleEnum.MANAGER.value),
            or_(
                Document.sensitivity.in_(
                    [SensitivityEnum.PUBLIC, SensitivityEnum.INTERNAL, SensitivityEnum.CONFIDENTIAL]
                ),
                and_(
                    Document.sensitivity == SensitivityEnum.RESTRICTED,
                    Document.department == d,
                ),
            ),
        ),
    )


def can_user_access_document(user: User, doc: Document) -> bool:
    """Pure-Python equivalent of `build_document_access_filter` for point checks."""
    r = role_value(user)
    d = dept_value(user)
    doc_dept = doc.department.value if isinstance(doc.department, DepartmentEnum) else str(doc.department)
    doc_sens = doc.sensitivity.value if isinstance(doc.sensitivity, SensitivityEnum) else str(doc.sensitivity)
    allowed = doc.allowed_roles or []

    if r == RoleEnum.ADMIN.value:
        return True
    if doc.owner_id and user.id and doc.owner_id == user.id:
        return True
    if r == RoleEnum.GUEST.value:
        return (RoleEnum.GUEST.value in allowed) and (doc_sens == SensitivityEnum.PUBLIC.value)
    if r not in allowed:
        return False
    if r == RoleEnum.EMPLOYEE.value:
        if doc_sens in (SensitivityEnum.PUBLIC.value, SensitivityEnum.INTERNAL.value):
            return True
        if doc_sens == SensitivityEnum.CONFIDENTIAL.value and doc_dept == d:
            return True
        return False
    # Manager
    if doc_sens in (
        SensitivityEnum.PUBLIC.value,
        SensitivityEnum.INTERNAL.value,
        SensitivityEnum.CONFIDENTIAL.value,
    ):
        return True
    if doc_sens == SensitivityEnum.RESTRICTED.value and doc_dept == d:
        return True
    return False


def can_user_upload(user: User) -> bool:
    """Determine if a user can upload new documents."""
    return role_value(user) in {RoleEnum.ADMIN.value, RoleEnum.MANAGER.value, RoleEnum.EMPLOYEE.value}


def can_user_approve(user: User) -> bool:
    """Determine if a user can approve or reject high-impact agent workflow steps."""
    return role_value(user) in {RoleEnum.ADMIN.value, RoleEnum.MANAGER.value}
