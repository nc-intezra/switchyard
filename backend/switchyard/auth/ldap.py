"""LDAP / Active Directory authentication.

Flow: bind with the service account, look the user up, then bind as the user
to check their password. Group membership decides the role.
"""

from dataclasses import dataclass

from ldap3 import ALL_ATTRIBUTES, Connection, Server
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

from switchyard.core.config import Settings
from switchyard.models import Role


@dataclass
class LdapIdentity:
    username: str
    display_name: str | None
    email: str | None
    role: Role


class LdapUnavailable(Exception):
    """The directory could not be reached or the service bind failed."""


class LdapAuthenticator:
    def __init__(self, settings: Settings, server: Server | None = None, **conn_kwargs) -> None:
        self.settings = settings
        self.server = server or Server(
            settings.ldap_uri, connect_timeout=settings.ldap_timeout_seconds
        )
        # Lets tests pass client_strategy=MOCK_SYNC.
        self.conn_kwargs = conn_kwargs

    def _connect(self, user: str, password: str) -> Connection:
        return Connection(
            self.server,
            user=user,
            password=password,
            receive_timeout=self.settings.ldap_timeout_seconds,
            **self.conn_kwargs,
        )

    def _role_for(self, groups: list[str]) -> Role | None:
        s = self.settings
        member_of = {g.lower() for g in groups}
        for dn, role in (
            (s.ldap_group_admin, Role.admin),
            (s.ldap_group_operator, Role.operator),
            (s.ldap_group_viewer, Role.viewer),
        ):
            if dn and dn.lower() in member_of:
                return role
        return None

    def authenticate(self, username: str, password: str) -> LdapIdentity | None:
        """Return the identity on success, None on bad credentials or no matching group."""
        if not password:
            # An empty password would be an anonymous bind, which many directories accept.
            return None
        s = self.settings
        try:
            service = self._connect(s.ldap_bind_dn, s.ldap_bind_password.get_secret_value())
            if not service.bind():
                raise LdapUnavailable("service account bind failed")
            search_filter = s.ldap_user_filter.format(username=escape_filter_chars(username))
            service.search(s.ldap_user_base_dn, search_filter, attributes=ALL_ATTRIBUTES)
            entries = list(service.entries)
            service.unbind()
        except LDAPException as exc:
            raise LdapUnavailable(str(exc)) from exc

        if len(entries) != 1:
            return None
        entry = entries[0]

        try:
            user_conn = self._connect(entry.entry_dn, password)
            ok = user_conn.bind()
            user_conn.unbind()
        except LDAPException as exc:
            raise LdapUnavailable(str(exc)) from exc
        if not ok:
            return None

        attrs = entry.entry_attributes_as_dict
        role = self._role_for([str(g) for g in attrs.get("memberOf", [])])
        if role is None:
            return None

        def first(name: str) -> str | None:
            values = attrs.get(name) or []
            return str(values[0]) if values else None

        return LdapIdentity(
            username=username.lower(),
            display_name=first("displayName"),
            email=first("mail"),
            role=role,
        )
