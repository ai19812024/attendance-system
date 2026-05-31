"use client";

import { Card, CardBody, CardHeader, CardSub, CardTitle } from "@/components/ui/card";
import { Heatmap } from "@/components/feature/dashboard/heatmap";
import { heatmap30 } from "@/lib/mock";
import { useDashboard } from "@/lib/hooks";

export default function AnalyticsPage() {
  const dash = useDashboard();

  return (
    <div>
      <div className="flex items-end justify-between mb-6">
        <div>
          <h1 className="text-h1 font-semibold tracking-tight text-text-1 m-0">Analytics</h1>
          <p className="text-meta text-text-3 m-0 mt-1">
            Trends across the active academic year
          </p>
        </div>
      </div>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Attendance · last 30 days</CardTitle>
            <CardSub>
              {dash.data
                ? `${dash.data.totalStudents} student(s) on roll`
                : "Mock data until the 30-day series endpoint lands"}
            </CardSub>
          </div>
        </CardHeader>
        <CardBody className="pt-3">
          <Heatmap cells={heatmap30} />
        </CardBody>
      </Card>

      <Card className="mt-4">
        <CardBody>
          <p className="text-meta text-text-3 m-0">
            Deeper analytics (cohort retention, per-class trends, late-arrival
            patterns) land in v2.9. The Reports page already exposes raw
            attendance + birthdays today.
          </p>
        </CardBody>
      </Card>
    </div>
  );
}
