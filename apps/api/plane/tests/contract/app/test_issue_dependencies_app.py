# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Contract tests for ``ProjectIssueDependencyEndpoint``.

The timeline draws dependency arrows from this payload, so it must return only
blocking relations between work items the requester can see in the project,
oriented as ``blocking_issue_id -> blocked_issue_id``.
"""

from uuid import uuid4

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Issue, IssueRelation, Project, ProjectMember, User, WorkspaceMember

URL = "/api/workspaces/{slug}/projects/{project_id}/issue-dependencies/"


def _make_project(workspace, owner, identifier):
    project = Project.objects.create(name=f"Project {identifier}", identifier=identifier, workspace=workspace)
    ProjectMember.objects.create(project=project, member=owner, workspace=workspace, role=20)
    return project


def _make_issue(name, project, author):
    issue = Issue(name=name, project=project, workspace=project.workspace)
    issue.save(created_by_id=author.id)
    return issue


def _relate(issue, related_issue, relation_type="blocked_by"):
    return IssueRelation.objects.create(
        issue=issue,
        related_issue=related_issue,
        relation_type=relation_type,
        project=issue.project,
        workspace=issue.workspace,
    )


def _pairs(response):
    return {(str(row["blocking_issue_id"]), str(row["blocked_issue_id"])) for row in response.data}


@pytest.fixture
def project(db, workspace, create_user):
    return _make_project(workspace, create_user, "DEP")


@pytest.mark.contract
class TestProjectIssueDependencies:
    @pytest.mark.django_db
    def test_returns_only_blocking_relations_inside_project(self, session_client, workspace, project, create_user):
        design = _make_issue("Design", project, create_user)
        build = _make_issue("Build", project, create_user)
        notes = _make_issue("Notes", project, create_user)
        other_project = _make_project(workspace, create_user, "OTH")
        external = _make_issue("External", other_project, create_user)

        _relate(build, design)  # build is blocked by design
        _relate(notes, design, "relates_to")
        _relate(build, external)

        response = session_client.get(URL.format(slug=workspace.slug, project_id=project.id))

        assert response.status_code == status.HTTP_200_OK
        assert _pairs(response) == {(str(design.id), str(build.id))}

    @pytest.mark.django_db
    def test_excludes_relations_to_archived_work_items(self, session_client, workspace, project, create_user):
        design = _make_issue("Design", project, create_user)
        build = _make_issue("Build", project, create_user)
        _relate(build, design)
        Issue.objects.filter(pk=design.pk).update(archived_at="2026-01-01")

        response = session_client.get(URL.format(slug=workspace.slug, project_id=project.id))

        assert response.status_code == status.HTTP_200_OK
        assert response.data == []

    @pytest.mark.django_db
    def test_restricted_guest_only_sees_relations_between_own_work_items(self, workspace, project, create_user):
        unique_id = uuid4().hex[:8]
        guest = User.objects.create(email=f"guest-{unique_id}@plane.so", username=f"guest_{unique_id}")
        WorkspaceMember.objects.create(workspace=workspace, member=guest, role=5)
        ProjectMember.objects.create(project=project, member=guest, workspace=workspace, role=5)
        client = APIClient()
        client.force_authenticate(user=guest)

        own_design = _make_issue("Guest design", project, guest)
        own_build = _make_issue("Guest build", project, guest)
        foreign = _make_issue("Owner task", project, create_user)
        _relate(own_build, own_design)
        _relate(own_build, foreign)

        response = client.get(URL.format(slug=workspace.slug, project_id=project.id))

        assert response.status_code == status.HTTP_200_OK
        assert _pairs(response) == {(str(own_design.id), str(own_build.id))}
