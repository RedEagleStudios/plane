/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { RefObject } from "react";
import { useState } from "react";
import { observer } from "mobx-react";
// ui
import { GANTT_TIMELINE_TYPE } from "@plane/types";
import type { IBlockUpdateData } from "@plane/types";
import { Loader } from "@plane/ui";
// components
import RenderIfVisible from "@/components/core/render-if-visible-HOC";
import { GanttLayoutListItemLoader } from "@/components/ui/loader/layouts/gantt-layout-loader";
//hooks
import { useIntersectionObserver } from "@/hooks/use-intersection-observer";
import { useIssuesStore } from "@/hooks/use-issue-layout-store";
import type { TSelectionHelper } from "@/hooks/use-multiple-select";
// local imports
import { useTimeLineChart } from "../../../../hooks/use-timeline-chart";
import { GanttDnDHOC } from "../gantt-dnd-HOC";
import { handleOrderChange } from "../utils";
import { IssuesSidebarBlock } from "./block";

/** sibling group of a row: its parent row key, or "" for top level rows */
const getRowGroup = (rowKey: string) => rowKey.slice(0, Math.max(rowKey.lastIndexOf("/"), 0));

type Props = {
  blockUpdateHandler: (block: any, payload: IBlockUpdateData) => void;
  canLoadMoreBlocks?: boolean;
  loadMoreBlocks?: () => void;
  ganttContainerRef: RefObject<HTMLDivElement>;
  blockIds: string[];
  enableReorder: boolean;
  enableSelection: boolean;
  showAllBlocks?: boolean;
  selectionHelpers?: TSelectionHelper;
  isEpic?: boolean;
  /** show sub-work item toggles that nest children below their parent */
  enableBlockExpansion?: boolean;
  /** sub-work items always sort manually among their siblings */
  enableSubBlockReorder?: (blockId: string) => boolean;
};

export const IssueGanttSidebar = observer(function IssueGanttSidebar(props: Props) {
  const {
    blockUpdateHandler,
    blockIds,
    enableReorder,
    enableSelection,
    loadMoreBlocks,
    canLoadMoreBlocks,
    ganttContainerRef,
    showAllBlocks = false,
    selectionHelpers,
    isEpic = false,
    enableBlockExpansion = false,
    enableSubBlockReorder,
  } = props;

  const { getBlockById, getVisibleRows } = useTimeLineChart(GANTT_TIMELINE_TYPE.ISSUE);

  const {
    issues: { getIssueLoader },
  } = useIssuesStore();

  const [intersectionElement, setIntersectionElement] = useState<HTMLDivElement | null>(null);

  const isPaginating = !!getIssueLoader();

  useIntersectionObserver(
    ganttContainerRef,
    isPaginating ? null : intersectionElement,
    loadMoreBlocks,
    "100% 0% 100% 0%"
  );

  const rows = getVisibleRows(showAllBlocks);
  // rows reorder among siblings: top level rows ("" group), or the sub-work items of one parent row
  const siblingIdsByGroup = new Map<string, string[]>();
  const lastRowKeyByGroup = new Map<string, string>();
  for (const row of rows) {
    const group = getRowGroup(row.key);
    const siblingIds = siblingIdsByGroup.get(group);
    if (siblingIds) siblingIds.push(row.id);
    else siblingIdsByGroup.set(group, [row.id]);
    lastRowKeyByGroup.set(group, row.key);
  }

  const handleOnDrop =
    (group: string) =>
    (draggingBlockId: string | undefined, droppedBlockId: string | undefined, dropAtEndOfList: boolean) =>
      handleOrderChange(
        draggingBlockId,
        droppedBlockId,
        dropAtEndOfList,
        // the top level sort order spans every loaded work item, including ones hidden from the chart
        group ? (siblingIdsByGroup.get(group) ?? []) : blockIds,
        getBlockById,
        blockUpdateHandler
      );

  return (
    <div>
      {blockIds ? (
        <>
          {rows.map((row) => {
            const block = getBlockById(row.id);
            const group = getRowGroup(row.key);
            const sidebarBlock = (isDragging: boolean) => (
              <IssuesSidebarBlock
                block={block}
                depth={row.depth}
                enableSelection={enableSelection && row.depth === 0}
                enableExpansion={enableBlockExpansion}
                isDragging={isDragging}
                selectionHelpers={selectionHelpers}
                isEpic={isEpic}
              />
            );

            return (
              <RenderIfVisible
                key={row.key}
                root={ganttContainerRef}
                horizontalOffset={100}
                verticalOffset={200}
                shouldRecordHeights={false}
                placeholderChildren={<GanttLayoutListItemLoader />}
              >
                <GanttDnDHOC
                  id={row.id}
                  group={group}
                  isLastChild={row.key === lastRowKeyByGroup.get(group)}
                  isDragEnabled={group ? !!enableSubBlockReorder?.(row.id) : enableReorder}
                  dragDisabledMessage={group ? "Sub-work items from other projects can't be reordered here" : undefined}
                  onDrop={handleOnDrop(group)}
                >
                  {sidebarBlock}
                </GanttDnDHOC>
              </RenderIfVisible>
            );
          })}
          {canLoadMoreBlocks && (
            <div ref={setIntersectionElement} className="p-2">
              <div className="flex h-10 w-full animate-pulse items-center justify-between gap-1.5 rounded-sm bg-layer-1 px-4 py-1.5 md:h-8 md:px-1" />
            </div>
          )}
        </>
      ) : (
        <Loader className="space-y-3 pr-2">
          <Loader.Item height="34px" />
          <Loader.Item height="34px" />
          <Loader.Item height="34px" />
          <Loader.Item height="34px" />
        </Loader>
      )}
    </div>
  );
});
