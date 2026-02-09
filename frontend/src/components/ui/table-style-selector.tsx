"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import { LayoutGrid, List, Table2, Rows3 } from "lucide-react";

export type TableStyle = "default" | "striped" | "bordered" | "compact";

export const tableStyles: Record<TableStyle, {
  name: string;
  icon: React.ReactNode;
  tableClass: string;
  rowClass: string;
  cellClass: string;
}> = {
  default: {
    name: "Estándar",
    icon: <Table2 className="h-4 w-4" />,
    tableClass: "",
    rowClass: "hover:bg-muted/50",
    cellClass: "py-3",
  },
  striped: {
    name: "Alternado",
    icon: <Rows3 className="h-4 w-4" />,
    tableClass: "",
    rowClass: "even:bg-muted/30 hover:bg-muted/50",
    cellClass: "py-3",
  },
  bordered: {
    name: "Con bordes",
    icon: <LayoutGrid className="h-4 w-4" />,
    tableClass: "[&_th]:border [&_td]:border",
    rowClass: "hover:bg-muted/50",
    cellClass: "py-3",
  },
  compact: {
    name: "Compacto",
    icon: <List className="h-4 w-4" />,
    tableClass: "text-xs",
    rowClass: "hover:bg-muted/50",
    cellClass: "py-1.5 px-2",
  },
};

interface TableStyleSelectorProps {
  value: TableStyle;
  onChange: (style: TableStyle) => void;
}

export function TableStyleSelector({ value, onChange }: TableStyleSelectorProps) {
  return (
    <div className="flex items-center border rounded-md">
      {(Object.keys(tableStyles) as TableStyle[]).map((style) => (
        <Button
          key={style}
          variant={value === style ? "secondary" : "ghost"}
          size="sm"
          className="h-9 px-2.5"
          onClick={() => onChange(style)}
          title={tableStyles[style].name}
        >
          {tableStyles[style].icon}
        </Button>
      ))}
    </div>
  );
}

export function useTableStyle(initialStyle: TableStyle = "default") {
  const [tableStyle, setTableStyle] = React.useState<TableStyle>(initialStyle);
  return {
    tableStyle,
    setTableStyle,
    styles: tableStyles[tableStyle],
  };
}
