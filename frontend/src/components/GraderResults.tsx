import type { GraderResult } from "../api/types";
import { humanize } from "../lib/format";
import { PassBadge } from "./Badge";

export function GraderResults({ results }: { results: GraderResult[] }) {
  return (
    <table className="table table--compact">
      <thead>
        <tr>
          <th scope="col">Grader</th>
          <th scope="col">Result</th>
          <th scope="col" className="numeric">
            Score
          </th>
          <th scope="col">Detail</th>
        </tr>
      </thead>
      <tbody>
        {results.map((result) => (
          <tr key={result.grader}>
            <th scope="row">{humanize(result.grader)}</th>
            <td>
              <PassBadge passed={result.passed} />
            </td>
            <td className="numeric">{result.score.toFixed(2)}</td>
            <td className="wrap">{result.detail}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
