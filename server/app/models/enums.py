from enum import StrEnum


class RoleCode(StrEnum):
    WORKER = "WORKER"
    TEAM_LEAD = "TEAM_LEAD"
    ADMIN = "ADMIN"


class TaskStatusCode(StrEnum):
    NEW = "NEW"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


class UserStatusCode(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
