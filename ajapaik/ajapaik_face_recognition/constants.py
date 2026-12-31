from enum import IntEnum


class AgeGroup(IntEnum):
    """Age group of a depicted person, as stored in the database."""

    CHILD = 0
    ADULT = 1
    ELDERLY = 2
    UNKNOWN = 3
    NOT_APPLICABLE = 4


class Gender(IntEnum):
    """Gender of a depicted person, as stored in the database."""

    FEMALE = 0
    MALE = 1
    UNKNOWN = 2
    NOT_APPLICABLE = 3
