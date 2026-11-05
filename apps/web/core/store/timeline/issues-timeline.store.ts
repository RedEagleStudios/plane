/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { sortBy } from "lodash-es";
import { action, autorun, makeObservable, observable, runInAction } from "mobx";
import type { TGanttDependency, TIssueDependency } from "@plane/types";
import { IssueRelationService } from "@/services/issue";
import type { RootStore } from "@/store/root.store";
import type { IBaseTimelineStore } from "@/store/timeline/base-timeline.store";
import { BaseTimeLineStore } from "@/store/timeline/base-timeline.store";

export interface IIssuesTimeLineStore extends IBaseTimelineStore {
  isDependencyEnabled: boolean;
  fetchDependencies: (workspaceSlug: string, projectId: string) => Promise<void>;
}

export class IssuesTimeLineStore extends BaseTimeLineStore implements IIssuesTimeLineStore {
  /** blocking relations of the current project, as loaded when the timeline opened */
  dependencies: TIssueDependency[] = [];

  issueRelationService = new IssueRelationService();

  constructor(_rootStore: RootStore) {
    super(_rootStore);

    makeObservable(this, {
      dependencies: observable.ref,
      fetchDependencies: action,
    });

    autorun(() => {
      const getIssueById = this.rootStore.issue.issues.getIssueById;
      this.updateBlocks(getIssueById);
    });
  }

  /** sub-work items in manual order, so they can be sorted by dragging in the sidebar */
  getBlockChildIds = (blockId: string) => {
    const childIds = this.rootStore.issue.issueDetail.subIssues.subIssuesByIssueId(blockId);
    const getIssueById = this.rootStore.issue.issues.getIssueById;
    if (!childIds) return undefined;
    // stable sort keeps the API order between equal sort orders
    return sortBy(childIds, (childId) => getIssueById(childId)?.sort_order ?? 0);
  };

  /**
   * Blocking links for the timeline. Relations edited after load live in the issue detail relation map,
   * so a side present there is authoritative: it can add links and veto stale loaded ones.
   */
  getDependencies = (): TGanttDependency[] => {
    const relationMap = this.rootStore.issue.issueDetail.relation.relationMap;
    const dependencies = new Map<string, TGanttDependency>();

    const isVetoed = (blockingId: string, blockedId: string) => {
      const blockedBy = relationMap[blockedId]?.blocked_by;
      const blocking = relationMap[blockingId]?.blocking;
      return (!!blockedBy && !blockedBy.includes(blockingId)) || (!!blocking && !blocking.includes(blockedId));
    };
    const addDependency = (blockingId: string, blockedId: string) => {
      if (!isVetoed(blockingId, blockedId)) dependencies.set(`${blockingId}:${blockedId}`, { blockingId, blockedId });
    };

    for (const dependency of this.dependencies)
      addDependency(dependency.blocking_issue_id, dependency.blocked_issue_id);
    for (const [issueId, relations] of Object.entries(relationMap)) {
      for (const blockingId of relations.blocked_by ?? []) addDependency(blockingId, issueId);
      for (const blockedId of relations.blocking ?? []) addDependency(issueId, blockedId);
    }

    return [...dependencies.values()];
  };

  fetchDependencies = async (workspaceSlug: string, projectId: string) => {
    const dependencies = await this.issueRelationService.listProjectDependencies(workspaceSlug, projectId);
    runInAction(() => {
      this.dependencies = dependencies;
    });
  };
}
