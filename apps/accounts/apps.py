from django.apps import AppConfig
from django.core import checks


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    label = "accounts"

    # Audit policy (SEC.4, docs/dev/audit-trail.md): users, credentials and permissions.
    audited_models = (
        "user",
        "passkeydevice",
        "recoverycodedevice",
        "recoverycode",
        "auth.group",  # managed in the user admin's audited GroupAdmin
        "otp_totp.totpdevice",  # written only by the audited MFA services
        "actionlinkuse",  # CORE.15: each spent link writes `accounts.action_link.signed_in`
        # CORE.15: an emailed link writes `accounts.action_link.sent` with its generation
        "actionlinkissue",
        "elevationgrant",  # CORE.25: grant and use are audited as `accounts.session.single_*`
        # CORE.19: prepare, approve and each send write `accounts.activation.*`
        "activationbatch",
        "activationrecipient",
    )
    unaudited_models = {
        "usersession": (
            "CORE.24 session index (bookkeeping of live sessions: device family, network "
            "prefix, last use); ending sessions is audited as `accounts.sessions.ended*`"
        ),
    }

    def ready(self) -> None:
        from .activation import register_activation_purpose

        register_activation_purpose()  # CORE.19
        from django.contrib.auth.signals import user_logged_in, user_login_failed

        from .checks import (
            check_breach_check_url,
            check_captcha_settings,
            check_mfa_middleware,
            check_shop_owner_check,
        )
        from .lifetimes import stamp_on_login
        from .password_reset import register_reset_purpose
        from .signals import (
            count_failed_login,
            flag_breached_on_login,
            index_session_on_login,
            reset_after_login,
            seed_language_on_login,
        )

        user_login_failed.connect(count_failed_login, dispatch_uid="accounts.count_failed_login")
        user_logged_in.connect(reset_after_login, dispatch_uid="accounts.reset_after_login")
        user_logged_in.connect(seed_language_on_login, dispatch_uid="accounts.seed_language")
        user_logged_in.connect(index_session_on_login, dispatch_uid="accounts.index_session")
        user_logged_in.connect(stamp_on_login, dispatch_uid="accounts.session_lifetime")
        user_logged_in.connect(flag_breached_on_login, dispatch_uid="accounts.breached_password")
        register_reset_purpose()  # CORE.33: the password reset link (CORE.15, no session)
        checks.register(check_captcha_settings, checks.Tags.security)
        checks.register(check_breach_check_url, checks.Tags.security)
        checks.register(check_mfa_middleware, checks.Tags.security)
        checks.register(check_shop_owner_check, checks.Tags.security)
