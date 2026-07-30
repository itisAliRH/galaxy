<script setup lang="ts">
import { faExternalLinkAlt } from "@fortawesome/free-solid-svg-icons";
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome";
import { computed } from "vue";

import { bytesToString } from "@/utils/utils";

import type { QuotaUsage } from "./model";

import QuotaUsageBar from "./QuotaUsageBar.vue";

interface QuotaUsageSummaryProps {
    /**
     * Usage details for every quota source available to the user.
     */
    quotaUsages: QuotaUsage[];
    /**
     * URL of the instance documentation describing storage and quotas.
     * No documentation link is displayed when omitted.
     * @default undefined
     */
    quotaUrl?: string;
}

const props = defineProps<QuotaUsageSummaryProps>();

const totalQuotaInBytes = computed(() => {
    const totalQuota = props.quotaUsages.reduce((acc, item) => acc + (item.quotaInBytes ?? 0), 0);
    return totalQuota;
});

const niceTotalQuota = computed(() => {
    return bytesToString(totalQuotaInBytes.value, true, undefined);
});

const allSourcesUnlimited = computed(() => {
    const allUnlimited = props.quotaUsages.every((usage) => usage.isUnlimited);
    return allUnlimited;
});

defineExpose({
    totalQuotaInBytes,
});
</script>

<template>
    <div class="quota-summary">
        <div class="text-center my-5">
            <div v-if="allSourcesUnlimited">
                <h2>You've got <b>unlimited</b> disk quota</h2>
                <h3 v-localize class="h-sm">All your storage sources have unlimited disk space. Enjoy!</h3>
            </div>
            <div v-else>
                <h2>
                    <span v-localize>You've got</span>
                    <b>{{ niceTotalQuota }}</b>
                    <span v-localize>of total disk quota</span>
                </h2>
                <h3 v-localize class="h-sm">
                    This is the maximum disk space that you can use across all your storage sources. Unlimited storage
                    sources are not taken into account
                </h3>
            </div>

            <a
                v-if="props.quotaUrl"
                class="quota-learn-more"
                :href="props.quotaUrl"
                target="_blank"
                rel="noopener noreferrer">
                <span v-localize>Learn more about storage</span>
                <FontAwesomeIcon :icon="faExternalLinkAlt" size="sm" />
            </a>
        </div>

        <div v-for="quotaUsage in props.quotaUsages" :key="quotaUsage.sourceLabel">
            <QuotaUsageBar :quota-usage="quotaUsage" class="quota-usage-bar" />
        </div>
    </div>
</template>

<style scoped lang="scss">
.quota-learn-more {
    display: inline-block;
    margin-top: 0.5rem;
}
</style>
