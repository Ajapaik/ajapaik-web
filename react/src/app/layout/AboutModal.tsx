import { useQuery } from "@tanstack/react-query";

import { statisticsRetrieve } from "../../core/api/generated/sdk.gen";
import { responseData } from "../../core/api/request";
import { Modal } from "../../core/components/Modal";
import { QueryStatus } from "../../core/components/QueryStatus";

export function AboutModal({ onClose }: { onClose: () => void }) {
  const { data, isPending, error, refetch } = useQuery({
    queryKey: ["statistics"],
    queryFn: ({ signal }) => responseData(statisticsRetrieve({ signal })),
  });

  return (
    <Modal title="About Ajapaik" size="lg" onClose={onClose}>
      <p>Everyone can help to enrich the data of historic pictures on Ajapaik!</p>
      <p>
        Ajapaik is crowdsourcing additional metadata about pictorial heritage. Ajapaik is mostly
        hosting old photos, but there are also paintings, graphic art and historic films on Ajapaik.
      </p>
      <QueryStatus isPending={isPending} error={error} onRetry={() => void refetch()}>
        {data && (
          <>
            <p>
              Ajapaik has <b>{data.photos_count}</b> historic pictures, out of which{" "}
              <b>{data.photos_geotagged_count}</b> pictures have been put on the map by{" "}
              <b>{data.contributing_users_count}</b> users and <b>{data.rephotos_count}</b>{" "}
              rephotographs for <b>{data.photos_with_rephotos_count}</b> pictures made by{" "}
              <b>{data.rephotographing_users_count}</b> users.
            </p>
            <p className="mb-0">
              There are <b>{data.person_annotation_count}</b> faces detected on the pictures, a
              person has been identified in <b>{data.person_annotation_count_with_person_album}</b>{" "}
              cases, age or gender is marked for{" "}
              <b>{data.person_annotation_count_with_subject_data}</b> faces.
            </p>
          </>
        )}
      </QueryStatus>
    </Modal>
  );
}
