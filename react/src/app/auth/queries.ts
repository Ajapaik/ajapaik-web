import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { authLoginCreate, authLogoutCreate, meRetrieve } from "../../core/api/generated/sdk.gen";
import type { CredentialsRequest, Session } from "../../core/api/generated/types.gen";
import { responseData } from "../../core/api/request";

const sessionKey = ["session"] as const;

/** The current visitor. Loading it also sets the CSRF cookie that writes need. */
export function useSession() {
  return useQuery({
    queryKey: sessionKey,
    queryFn: ({ signal }) => responseData(meRetrieve({ signal })),
  });
}

// Other data depends on the visitor, e.g. likes and permissions, so it is loaded again.
function replaceSession(queryClient: QueryClient, session: Session): void {
  queryClient.setQueryData(sessionKey, session);
  void queryClient.invalidateQueries({ predicate: (query) => query.queryKey[0] !== sessionKey[0] });
}

export function useLoginMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (credentials: CredentialsRequest) =>
      responseData(authLoginCreate({ body: credentials })),
    onSuccess: (session) => replaceSession(queryClient, session),
  });
}

export function useLogoutMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => responseData(authLogoutCreate()),
    onSuccess: (session) => replaceSession(queryClient, session),
  });
}
