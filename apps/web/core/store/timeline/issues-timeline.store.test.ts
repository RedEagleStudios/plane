/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observable } from "mobx";
import { describe, expect, it, vi } from "vitest";
import type { TIssueRelationMap } from "@plane/types";
import type { RootStore } from "@/store/root.store";
vi.mock("@/lib/store-context", () => ({ rootStore: {} }));

import { IssuesTimeLineStore } from "./issues-timeline.store";

function createStore({
  subIssues = {},
  relationMap = {},
  sortOrders = observable.map<string, number>(),
}: {
  subIssues?: Record<string, string[]>;
  relationMap?: TIssueRelationMap;
  sortOrders?: Map<string, number>;
} = {}) {
  const rootStore = {
    issue: {
      issues: { getIssueById: (id: string) => ({ id, name: id, sort_order: sortOrders.get(id) ?? 0 }) },
      issueDetail: {
        subIssues: { subIssuesByIssueId: (id: string) => subIssues[id] },
        relation: { relationMap: observable(relationMap) },
      },
    },
  } as unknown as RootStore;

  return new IssuesTimeLineStore(rootStore);
}

describe("IssuesTimeLineStore rows", () => {
  it("nests expanded children below their parent with keys unique per row", () => {
    const store = createStore({ subIssues: { parent: ["child", "sibling"], child: ["grandchild"] } });
    store.setBlockIds(["parent", "child"]);
    store.toggleBlockExpanded("parent");
    store.toggleBlockExpanded("child");

    expect(store.rows).toEqual([
      { key: "parent", id: "parent", depth: 0, parentId: undefined },
      { key: "parent/child", id: "child", depth: 1, parentId: "parent" },
      { key: "parent/child/grandchild", id: "grandchild", depth: 2, parentId: "child" },
      { key: "parent/sibling", id: "sibling", depth: 1, parentId: "parent" },
      { key: "child", id: "child", depth: 0, parentId: undefined },
      { key: "child/grandchild", id: "grandchild", depth: 1, parentId: "child" },
    ]);
  });

  it("hides children again once the parent is collapsed", () => {
    const store = createStore({ subIssues: { parent: ["child"] } });
    store.setBlockIds(["parent"]);
    store.toggleBlockExpanded("parent");
    store.toggleBlockExpanded("parent");

    expect(store.rows.map((row) => row.key)).toEqual(["parent"]);
  });

  it("stops at a hierarchy cycle instead of recursing forever", () => {
    const store = createStore({ subIssues: { a: ["b"], b: ["a"] } });
    store.setBlockIds(["a"]);
    store.toggleBlockExpanded("a");
    store.toggleBlockExpanded("b");

    expect(store.rows.map((row) => row.key)).toEqual(["a", "a/b"]);
  });

  it("orders children by their manual sort order and follows sort order updates", () => {
    const sortOrders = observable.map({ script: 100, recording: 200, editing: 300 });
    // the sub-work items endpoint returns newest first
    const store = createStore({ subIssues: { video: ["editing", "recording", "script"] }, sortOrders });
    store.setBlockIds(["video"]);
    store.toggleBlockExpanded("video");

    expect(store.rows.map((row) => row.id)).toEqual(["video", "script", "recording", "editing"]);

    // dropping editing between script and recording
    sortOrders.set("editing", 150);
    expect(store.rows.map((row) => row.id)).toEqual(["video", "script", "editing", "recording"]);
  });
});

describe("IssuesTimeLineStore dependencies", () => {
  const loaded = [{ id: "relation", blocking_issue_id: "design", blocked_issue_id: "build" }];

  it("keeps loaded blocking relations no fresher relation data contradicts", () => {
    const store = createStore();
    store.dependencies = loaded;

    expect(store.getDependencies()).toEqual([{ blockingId: "design", blockedId: "build" }]);
  });

  it("drops a loaded relation removed in the work item detail", () => {
    const store = createStore({
      relationMap: { build: { blocked_by: [], blocking: [], relates_to: [], duplicate: [] } },
    });
    store.dependencies = loaded;

    expect(store.getDependencies()).toEqual([]);
  });

  it("adds relations created in the work item detail after the timeline loaded", () => {
    const store = createStore({
      relationMap: { ship: { blocked_by: ["build"], blocking: [], relates_to: [], duplicate: [] } },
    });
    store.dependencies = loaded;

    expect(store.getDependencies()).toEqual([
      { blockingId: "design", blockedId: "build" },
      { blockingId: "build", blockedId: "ship" },
    ]);
  });
});
