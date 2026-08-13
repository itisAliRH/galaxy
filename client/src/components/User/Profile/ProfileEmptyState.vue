<script setup lang="ts">
import { faCog, faFile, faHdd, faSitemap, faStar } from "@fortawesome/free-solid-svg-icons";
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome";
import { computed } from "vue";

import GButton from "@/components/BaseComponents/GButton.vue";
import Heading from "@/components/Common/Heading.vue";

interface Props {
    /**
     * Whether the owner is looking at their own empty page. Owners get the
     * routes that fill it; visitors get one quiet line and nothing to do.
     * @default false
     */
    owner?: boolean;
    /**
     * Name the page belongs to, used in the visitor's line.
     * @default undefined
     */
    name?: string;
}

const props = withDefaults(defineProps<Props>(), {
    owner: false,
    name: undefined,
});

const visitorMessage = computed(() =>
    props.name ? `${props.name} hasn't shared anything yet.` : "Nothing has been shared here yet.",
);

/** Each route publishes one kind of item the page can then list. */
const ACTIONS = [
    { icon: faSitemap, label: "Publish a workflow", to: "/workflows/list" },
    { icon: faHdd, label: "Publish a history", to: "/histories/list" },
    { icon: faFile, label: "Write a page", to: "/pages/list" },
];
</script>

<template>
    <div v-if="!props.owner" class="profile-empty-visitor font-italic text-center">
        {{ visitorMessage }}
    </div>

    <div v-else class="profile-empty-owner d-flex flex-column align-items-start" data-description="profile empty state">
        <Heading h2 size="md" class="mb-0">
            <FontAwesomeIcon class="profile-empty-icon mr-1" :icon="faStar" fixed-width />
            <span v-localize>Your page is empty</span>
        </Heading>

        <p v-localize class="profile-empty-lead mb-0">
            Sections fill themselves in: publish an item and it shows up here. Starring a tool in the tool panel
            features it on your page.
        </p>

        <div class="profile-empty-actions d-flex flex-wrap">
            <GButton v-for="action in ACTIONS" :key="action.to" color="grey" size="small" outline :to="action.to">
                <FontAwesomeIcon :icon="action.icon" />
                <span v-localize>{{ action.label }}</span>
            </GButton>

            <GButton color="grey" size="small" outline to="/user/profile-settings">
                <FontAwesomeIcon :icon="faCog" />
                <span v-localize>Page settings</span>
            </GButton>
        </div>
    </div>
</template>

<style scoped lang="scss">
@import "@/style/scss/theme/blue.scss";

.profile-empty-visitor {
    font-size: $font-size-base * 0.95;
    opacity: 0.7;
}

.profile-empty-owner {
    gap: 0.75rem;
    padding: 1.5rem;
    border: 1px dashed $border-color;
    border-radius: $border-radius-base;

    .profile-empty-icon {
        color: $brand-primary;
    }

    .profile-empty-lead {
        font-size: $font-size-base * 0.95;
        opacity: 0.8;
    }

    .profile-empty-actions {
        gap: 0.5rem;
    }
}
</style>
