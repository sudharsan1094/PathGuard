import { queryOptions } from "@tanstack/react-query";
import { notFound } from "@tanstack/react-router";

import { pathguard } from "./client";

export const repositoriesQuery = queryOptions({
  queryKey: ["repositories"],
  queryFn: () => pathguard.listRepositories(),
});

export const repositoryQuery = (repositoryId: string) =>
  queryOptions({
    queryKey: ["repositories", repositoryId],
    queryFn: async () => {
      const repository = await pathguard.getRepository(repositoryId);
      if (!repository) throw notFound();
      return repository;
    },
    retry: false,
  });

export const repairJobsQuery = (repositoryId?: string) =>
  queryOptions({
    queryKey: ["repair-jobs", { repositoryId: repositoryId ?? null }],
    queryFn: () => pathguard.listRepairJobs(repositoryId === undefined ? {} : { repositoryId }),
  });

export const repairJobQuery = (jobId: string) =>
  queryOptions({
    queryKey: ["repair-jobs", "detail", jobId],
    queryFn: async () => {
      const job = await pathguard.getRepairJob(jobId);
      if (!job) throw notFound();
      return job;
    },
    retry: false,
  });
