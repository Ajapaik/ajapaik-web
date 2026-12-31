import { Modal } from "../../core/components/Modal";
import { QueryStatus } from "../../core/components/QueryStatus";
import { useAlbumLeaderboard } from "./queries";

/** The users who have contributed most to an album, like the legacy contributors' leaderboard. */
export function AlbumLeaderboardModal({
  albumId,
  onClose,
}: {
  albumId: number;
  onClose: () => void;
}) {
  const { data, isPending, error, refetch } = useAlbumLeaderboard(albumId);
  return (
    <Modal
      title={data ? `Contributors' leaderboard: ${data.album.name}` : "Contributors' leaderboard"}
      size="md"
      onClose={onClose}
    >
      <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
        {data && data.results.length === 0 && (
          <p className="mb-0">Nobody has contributed to this album yet.</p>
        )}
        {data && data.results.length > 0 && (
          <table className="table table-sm table-striped mb-0">
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">User</th>
                <th scope="col" className="text-end">
                  Points
                </th>
              </tr>
            </thead>
            <tbody>
              {data.results.map((entry) => (
                <tr key={entry.user.id}>
                  <td>{entry.position}</td>
                  <td>
                    <a href={entry.user.profile_url} target="_blank" rel="noreferrer">
                      {entry.user.display_name}
                    </a>
                  </td>
                  <td className="text-end">{entry.score}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {data?.me && (
          <p className="mt-3 mb-0 fw-bold">
            You are number {data.me.position} with {data.me.score} points.
          </p>
        )}
      </QueryStatus>
    </Modal>
  );
}
