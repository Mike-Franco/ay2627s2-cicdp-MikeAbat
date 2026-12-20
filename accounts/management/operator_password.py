import getpass
import warnings

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError


def ask_operator_password(operator, prompt="Operator password: ", *, read_password=None):
    read_password = read_password or getpass.getpass
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = read_password(prompt)
            confirmation = read_password("Confirm password: ")
    except (getpass.GetPassWarning, EOFError, OSError, KeyboardInterrupt) as error:
        raise CommandError("Hidden password input is unavailable.") from error
    if password != confirmation:
        raise CommandError("Passwords do not match.")
    if not password:
        raise CommandError("Password cannot be blank.")
    try:
        validate_password(password, operator)
    except ValidationError as error:
        raise CommandError("Password does not meet the configured policy: " + " ".join(error.messages)) from error
    return password
