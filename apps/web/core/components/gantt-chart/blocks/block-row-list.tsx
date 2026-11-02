/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// components
import type { IBlockUpdateData, IGanttBlock } from "@plane/types";
import RenderIfVisible from "@/components/core/render-if-visible-HOC";
// hooks
import { BlockRow } from "@/components/gantt-chart/blocks/block-row";
import { BLOCK_HEIGHT } from "@/components/gantt-chart/constants";
import type { TSelectionHelper } from "@/hooks/use-multiple-select";
import { useTimeLineChartStore } from "@/hooks/use-timeline-chart";

export type GanttChartBlocksProps = {
  blockUpdateHandler: (block: any, payload: IBlockUpdateData) => void;
  handleScrollToBlock: (block: IGanttBlock) => void;
  enableAddBlock: boolean | ((blockId: string) => boolean);
  showAllBlocks: boolean;
  selectionHelpers: TSelectionHelper;
  ganttContainerRef: React.RefObject<HTMLDivElement>;
};

export const GanttChartRowList = observer(function GanttChartRowList(props: GanttChartBlocksProps) {
  const {
    blockUpdateHandler,
    handleScrollToBlock,
    enableAddBlock,
    showAllBlocks,
    selectionHelpers,
    ganttContainerRef,
  } = props;
  const { getVisibleRows } = useTimeLineChartStore();

  return (
    <div className="absolute top-0 left-0 w-max min-w-full">
      {getVisibleRows(showAllBlocks).map((row) => (
        <RenderIfVisible
          key={row.key}
          root={ganttContainerRef}
          horizontalOffset={100}
          verticalOffset={200}
          classNames="relative min-w-full w-max"
          placeholderChildren={<div className="pointer-events-none w-full" style={{ height: `${BLOCK_HEIGHT}px` }} />}
          shouldRecordHeights={false}
        >
          <BlockRow
            blockId={row.id}
            rowKey={row.key}
            blockUpdateHandler={blockUpdateHandler}
            handleScrollToBlock={handleScrollToBlock}
            enableAddBlock={typeof enableAddBlock === "function" ? enableAddBlock(row.id) : enableAddBlock}
            selectionHelpers={selectionHelpers}
          />
        </RenderIfVisible>
      ))}
    </div>
  );
});
