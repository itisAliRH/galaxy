<script setup lang="ts">
import { faEye, faGripLines, faThumbtack } from "@fortawesome/free-solid-svg-icons";
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome";
import { computed, onMounted, ref } from "vue";
import draggable from "vuedraggable";

import type { components } from "@/api/schema";

import {
    DEFAULT_SECTION_ITEMS,
    MAX_VISIBLE_TAGS,
    type ProfileListItem,
    type ProfileSectionDefinition,
} from "./sections";

import ProfileSection from "./ProfileSection.vue";
import GButton from "@/components/BaseComponents/GButton.vue";
import StatelessTags from "@/components/TagsMultiselect/StatelessTags.vue";
import UtcDate from "@/components/UtcDate.vue";

type SectionLayout = components["schemas"]["UserProfileSectionLayout"];

interface Props {
    /**
     * Definition of the section to render
     */
    definition: ProfileSectionDefinition;
    /**
     * Username whose published items are listed
     */
    username: string;
    /**
     * Whether the owner is viewing: enables pin, reorder, limit, and eye controls
     * @default false
     */
    editable?: boolean;
    /**
     * The owner's layout settings for this section (limit, pins, manual order)
     * @default undefined
     */
    layout?: SectionLayout;
    /**
     * Upper bound for the configurable item limit
     * @default 20
     */
    maxItems?: number;
    /**
     * Whether the section is visible to visitors
     * @default true
     */
    visible?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
    editable: false,
    layout: undefined,
    maxItems: 20,
    visible: true,
});

const emit = defineEmits<{
    (e: "loaded", hasContent: boolean): void;
    (e: "toggle-visible", value: boolean): void;
    (e: "update:layout", value: SectionLayout): void;
    (e: "preview", item: ProfileListItem): void;
}>();

const loading = ref(true);
const items = ref<ProfileListItem[]>([]);
const total = ref(0);
const search = ref("");

const limit = computed(() => props.layout?.limit ?? DEFAULT_SECTION_ITEMS);
const pinned = computed(() => props.layout?.pinned ?? []);
const pinnedSet = computed(() => new Set(pinned.value));
const searching = computed(() => search.value.trim().length > 0);

/** All fetched items: pinned first (in pin order), then manual order, then newest first. */
const orderedItems = computed(() => {
    const byId = new Map(items.value.map((item) => [item.id, item]));
    const pinnedItems = pinned.value
        .map((id) => byId.get(id))
        .filter((item): item is ProfileListItem => item !== undefined);
    const orderIndex = new Map((props.layout?.item_order ?? []).map((id, index) => [id, index]));
    const rest = items.value
        .filter((item) => !pinnedSet.value.has(item.id))
        .sort((a, b) => {
            const aIndex = orderIndex.get(a.id) ?? Infinity;
            const bIndex = orderIndex.get(b.id) ?? Infinity;
            if (aIndex !== bIndex) {
                return aIndex - bIndex;
            }
            // items.value arrives newest first; keep that order for untouched items
            return items.value.indexOf(a) - items.value.indexOf(b);
        });
    return [...pinnedItems, ...rest];
});

/**
 * The rows on screen — a writable computed so vuedraggable can commit a drop.
 * Displayed rows are always a prefix of orderedItems, so a reorder within
 * them merges back by simple concatenation with the off-screen tail. While a
 * search is active the list is a filtered view instead and dragging is off.
 */
const displayedItems = computed({
    get: () => {
        if (searching.value) {
            const query = search.value.trim().toLowerCase();
            return orderedItems.value.filter((item) => item.name.toLowerCase().includes(query));
        }
        return orderedItems.value.slice(0, limit.value);
    },
    set: (reordered: ProfileListItem[]) => {
        if (searching.value) {
            return;
        }
        const offScreen = orderedItems.value.slice(limit.value);
        const fullOrder = [...reordered, ...offScreen];
        const newPinned = [
            ...reordered.filter((item) => pinnedSet.value.has(item.id)).map((item) => item.id),
            ...pinned.value.filter((id) => !reordered.some((item) => item.id === id)),
        ];
        emitLayout({ pinned: newPinned, item_order: fullOrder.map((item) => item.id) });
    },
});

const showCard = computed(() => {
    if (props.editable) {
        return true;
    }
    return props.visible && !loading.value && items.value.length > 0;
});

const dragDisabled = computed(() => !props.editable || !props.visible || searching.value);

function emitLayout(changes: SectionLayout) {
    emit("update:layout", {
        limit: props.layout?.limit,
        pinned: pinned.value,
        item_order: props.layout?.item_order,
        ...changes,
    });
}

function isPinned(item: ProfileListItem) {
    return pinnedSet.value.has(item.id);
}

function togglePin(item: ProfileListItem) {
    const newPinned = isPinned(item) ? pinned.value.filter((id) => id !== item.id) : [...pinned.value, item.id];
    emitLayout({ pinned: newPinned });
}

function onLimitChange(value: number) {
    emitLayout({ limit: value });
}

/** Only the owner's fold state is the section's stored default; a visitor's stays local. */
function onCollapsedChange(value: boolean) {
    if (props.editable) {
        emitLayout({ collapsed: value });
    }
}

/** Pinned items only reorder within the pinned block; unpinned items stay below it. */
function onMove(event: {
    draggedContext: { element: ProfileListItem };
    relatedContext: { element?: ProfileListItem };
}) {
    const dragged = event.draggedContext.element;
    const related = event.relatedContext.element;
    if (!related) {
        return true;
    }
    return isPinned(dragged) === isPinned(related);
}

async function load() {
    loading.value = true;
    try {
        const result = await props.definition.fetch(props.username);
        items.value = result.items;
        total.value = result.total;
    } catch {
        // The card is optional page content — render nothing on failure.
        items.value = [];
        total.value = 0;
    } finally {
        loading.value = false;
        emit("loaded", items.value.length > 0);
    }
}

onMounted(load);
</script>

<template>
    <ProfileSection
        v-if="showCard"
        :collapsed="props.layout?.collapsed ?? false"
        :count="total"
        :editable="props.editable"
        :icon="props.definition.icon"
        :limit="limit"
        :max-items="props.maxItems"
        :search="search"
        :searchable="props.editable && items.length > 0"
        show-limit
        :title="props.definition.label"
        :visible="props.visible"
        @toggle-visible="emit('toggle-visible', $event)"
        @update:collapsed="onCollapsedChange"
        @update:limit="onLimitChange"
        @update:search="search = $event">
        <div v-if="!loading && items.length > 0" class="card p-3 profile-list">
            <draggable
                v-model="displayedItems"
                :disabled="dragDisabled"
                :force-fallback="true"
                ghost-class="profile-list-ghost"
                handle=".profile-list-grip"
                :move="onMove">
                <div
                    v-for="item in displayedItems"
                    :key="item.id"
                    class="profile-list-item d-flex align-items-start"
                    :class="{ 'profile-list-item-pinned': isPinned(item) }">
                    <span
                        v-if="props.editable"
                        class="profile-list-grip"
                        :class="{ 'profile-list-grip-disabled': dragDisabled }"
                        title="Drag to reorder">
                        <FontAwesomeIcon :icon="faGripLines" fixed-width />
                    </span>

                    <div class="profile-list-body d-flex flex-column flex-fill">
                        <router-link class="profile-list-link d-flex flex-column" :to="props.definition.itemUrl(item)">
                            <!-- ui-link: item names read as links here the same
                                 way they do in the app's grids -->
                            <span class="profile-list-name ui-link font-weight-bold">{{ item.name }}</span>

                            <span v-if="item.description" class="profile-list-description">{{ item.description }}</span>

                            <span v-if="item.updateTime" class="profile-list-meta">
                                updated <UtcDate :date="item.updateTime" mode="elapsed" />
                            </span>
                        </router-link>

                        <!-- outside the link: StatelessTags renders its own
                             buttons, which must not nest inside an anchor -->
                        <StatelessTags
                            v-if="item.tags && item.tags.length > 0"
                            class="profile-list-tags"
                            disabled
                            :max-visible-tags="MAX_VISIBLE_TAGS"
                            :value="item.tags" />
                    </div>

                    <GButton
                        v-if="props.definition.preview"
                        class="profile-list-preview"
                        color="grey"
                        size="small"
                        transparent
                        title="Preview"
                        @click="emit('preview', item)">
                        <FontAwesomeIcon :icon="faEye" fixed-width />
                    </GButton>

                    <FontAwesomeIcon
                        v-if="!props.editable && isPinned(item)"
                        class="profile-list-pin-marker"
                        :icon="faThumbtack"
                        title="Pinned" />

                    <GButton
                        v-if="props.editable"
                        class="profile-list-pin"
                        :class="{ 'profile-list-pin-active': isPinned(item) }"
                        color="grey"
                        size="small"
                        transparent
                        :disabled="!props.visible"
                        :pressed="isPinned(item)"
                        :title="isPinned(item) ? 'Unpin from the top' : 'Pin to the top'"
                        @click="togglePin(item)">
                        <FontAwesomeIcon :icon="faThumbtack" fixed-width />
                    </GButton>
                </div>
            </draggable>

            <div v-if="searching && displayedItems.length === 0" v-localize class="profile-list-empty font-italic">
                No items match the search.
            </div>

            <router-link
                v-if="!searching && total > limit"
                class="profile-list-more align-self-start"
                :to="props.definition.listUrl(props.username)">
                View all {{ total }} →
            </router-link>
        </div>

        <div v-else-if="!loading && props.editable" v-localize class="profile-list-empty font-italic">
            {{ props.definition.emptyHint }}
        </div>
    </ProfileSection>
</template>

<style scoped lang="scss">
@import "@/style/scss/theme/blue.scss";

.profile-list {
    gap: 0.5rem;

    .profile-list-item {
        gap: 0.5rem;
        padding: 0.5rem 0.75rem;
        border: $border-default;
        border-radius: $border-radius-base;
        margin-bottom: 0.5rem;

        &:last-child {
            margin-bottom: 0;
        }

        &:hover {
            background: $gray-200;
        }
    }

    .profile-list-ghost {
        opacity: 0.4;
    }

    .profile-list-grip {
        cursor: grab;
        opacity: 0.35;

        &:hover {
            opacity: 0.9;
        }

        &.profile-list-grip-disabled {
            pointer-events: none;
            opacity: 0.15;
        }
    }

    .profile-list-body {
        min-width: 0;

        .profile-list-tags {
            margin-top: 0.15rem;
        }
    }

    .profile-list-link {
        min-width: 0;
        overflow-wrap: anywhere;
        gap: 0.15rem;
        text-decoration: none;
        cursor: pointer;

        &:hover {
            text-decoration: none;
        }

        .profile-list-name {
            // `.ui-link` is `display: inline`; the row needs it to wrap as a block
            display: block;
        }

        .profile-list-description {
            font-size: $font-size-base * 0.9;
            color: $text-muted;
            // keep rows scannable: long descriptions stop after two lines
            display: -webkit-box;
            -webkit-line-clamp: 2;
            -webkit-box-orient: vertical;
            overflow: hidden;
        }

        .profile-list-meta {
            font-size: $font-size-base * 0.85;
            color: $text-muted;
            opacity: 0.8;
        }
    }

    .profile-list-pin-marker {
        opacity: 0.5;
    }

    // always visible so the affordance is discoverable; hover only lifts it
    .profile-list-preview {
        background: none;
        color: inherit;
        opacity: 0.5;

        &:hover,
        &:focus-visible {
            opacity: 1;
        }
    }

    .profile-list-pin {
        background: none;
        color: inherit;
        opacity: 0;

        &.profile-list-pin-active {
            opacity: 0.9;
        }

        &:focus-visible {
            opacity: 1;
        }

        &:disabled {
            pointer-events: none;
        }
    }

    .profile-list-item:hover .profile-list-pin,
    .profile-list-item:focus-within .profile-list-pin {
        opacity: 0.5;

        &:hover,
        &:focus-visible,
        &.profile-list-pin-active {
            opacity: 1;
        }
    }

    .profile-list-more {
        font-size: $font-size-base * 0.9;
        font-weight: 600;
    }
}

.profile-list-empty {
    font-size: $font-size-base * 0.9;
    opacity: 0.7;
}
</style>
