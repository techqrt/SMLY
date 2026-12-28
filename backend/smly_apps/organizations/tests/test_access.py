from smly_apps.organizations.tests.base import SOCIETIES, SUPER, OrganizationTestCase


class AccessMatrixTests(OrganizationTestCase):
    def rwp_only(self) -> list:
        organization, society, admin = self.organization.pk, self.green.pk, self.admin_membership.pk
        return [
            ("get", f"{SUPER}organizations/"),
            ("get", f"{SUPER}organizations/{organization}/"),
            ("patch", f"{SUPER}organizations/{organization}/"),
            ("get", f"{SUPER}settings/"),
            ("patch", f"{SUPER}settings/"),
            ("get", f"{SUPER}societies/"),
            ("post", f"{SUPER}societies/"),
            ("get", f"{SUPER}societies/{society}/"),
            ("patch", f"{SUPER}societies/{society}/"),
            ("delete", f"{SUPER}societies/{society}/"),
            ("get", f"{SUPER}admins/"),
            ("post", f"{SUPER}admins/"),
            ("get", f"{SUPER}admins/{admin}/"),
            ("patch", f"{SUPER}admins/{admin}/"),
            ("delete", f"{SUPER}admins/{admin}/"),
            ("post", SOCIETIES),
            ("delete", f"{SOCIETIES}{society}/"),
        ]

    def test_rwp_only_endpoints(self):
        for method, url in self.rwp_only():
            for user, expected in (
                (None, 401), (self.admin, 403), (self.owner, 403), (self.guard, 403), (self.nobody, 403),
            ):
                with self.subTest(method=method, url=url, user=user and user.phone):
                    self.assertEqual(self.call(user, method, url, {}).status_code, expected)

    def test_manager_endpoints_refuse_residents_and_guards(self):
        society = f"{SOCIETIES}{self.green.pk}/"
        for method, url in (("patch", society), ("get", society + "settings/"), ("patch", society + "settings/")):
            for user, expected in ((None, 401), (self.owner, 403), (self.guard, 403), (self.nobody, 403)):
                with self.subTest(method=method, url=url, user=user and user.phone):
                    self.assertEqual(self.call(user, method, url, {}).status_code, expected)

    def test_members_read_only_their_own_society(self):
        for user in (self.admin, self.owner, self.guard):
            with self.subTest(user=user.phone):
                self.assertEqual(self.names(user, SOCIETIES), ["Society GREEN"])
                self.data(self.call(user, "get", f"{SOCIETIES}{self.green.pk}/"))
                for society in (self.blue, self.other):
                    self.data(self.call(user, "get", f"{SOCIETIES}{society.pk}/"), 404)

    def test_admin_cannot_reach_other_societies(self):
        for society in (self.blue, self.other):
            url = f"{SOCIETIES}{society.pk}/"
            self.data(self.call(self.admin, "patch", url, {"city": "x"}), 404)
            self.data(self.call(self.admin, "get", url + "settings/"), 404)
            self.data(self.call(self.admin, "patch", url + "settings/", {"currency": "USD"}), 404)

    def test_rwp_cannot_reach_another_organization(self):
        self.assertEqual(self.names(self.rwp, SOCIETIES), ["Society BLUE", "Society GREEN"])
        self.assertEqual(self.names(self.rwp, f"{SUPER}organizations/"), ["RWP"])
        other = self.other
        for method, url in (
            ("get", f"{SUPER}societies/{other.pk}/"),
            ("patch", f"{SUPER}societies/{other.pk}/"),
            ("delete", f"{SUPER}societies/{other.pk}/"),
            ("get", f"{SOCIETIES}{other.pk}/settings/"),
            ("get", f"{SUPER}organizations/{other.organization_id}/"),
            ("patch", f"{SUPER}organizations/{other.organization_id}/"),
        ):
            with self.subTest(url=url):
                self.data(self.call(self.rwp, method, url, {"name": "x"}), 404)
        body = {"society_id": other.pk, "name": "x", "phone": "9100000050"}
        self.data(self.call(self.rwp, "post", f"{SUPER}admins/", body), 404)

    def test_header_selects_one_society(self):
        rows = self.data(self.call(self.rwp, "get", SOCIETIES, HTTP_X_SOCIETY_ID=str(self.blue.pk)))["data"]
        self.assertEqual([row["code"] for row in rows], ["BLUE"])
        self.data(self.call(self.admin, "get", SOCIETIES, HTTP_X_SOCIETY_ID=str(self.blue.pk)), 404)

    def test_no_organization_create_or_delete(self):
        self.data(self.call(self.rwp, "post", f"{SUPER}organizations/", {"name": "Second"}), 405)
        self.data(self.call(self.rwp, "delete", f"{SUPER}organizations/{self.organization.pk}/"), 405)
