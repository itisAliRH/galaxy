<script setup lang="ts">
import { faArrowLeft, faCheck, faCog, faEye, faPencilAlt, faSpinner, faTimes } from "@fortawesome/free-solid-svg-icons";
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome";
import { storeToRefs } from "pinia";
import { computed, onMounted, ref, set, watch } from "vue";
import { useRouter } from "vue-router/composables";
import draggable from "vuedraggable";

import { GalaxyApi } from "@/api";
import type { components } from "@/api/schema";
import { useConfig } from "@/composables/config";
import { Toast } from "@/composables/toast";
import { useUserStore } from "@/stores/userStore";
import { validationErrorMessage } from "@/utils/validation-errors";

import {
    DEFAULT_PROFILE_COLUMNS,
    DEFAULT_SECTION_ORDER,
    MAX_PROFILE_COLUMNS,
    PROFILE_SECTIONS,
    type ProfileColumn,
    type ProfileListItem,
    type ProfileSectionDefinition,
    TOOLS_SECTION_DEFAULT_COLUMN,
    TOOLS_SECTION_KEY,
} from "./sections";

import ProfileEmptyState from "./ProfileEmptyState.vue";
import ProfileIdentity from "./ProfileIdentity.vue";
import ProfileItemPreviewModal from "./ProfileItemPreviewModal.vue";
import ProfileListCard from "./ProfileListCard.vue";
import ProfileReadmeCard from "./ProfileReadmeCard.vue";
import ProfileToolsCard from "./ProfileToolsCard.vue";
import GAlert from "@/components/BaseComponents/GAlert.vue";
import GButton from "@/components/BaseComponents/GButton.vue";
import GButtonGroup from "@/components/BaseComponents/GButtonGroup.vue";
import Heading from "@/components/Common/Heading.vue";

type PublicUserProfile = components["schemas"]["PublicUserProfile"];
type UserProfileDetail = components["schemas"]["UserProfileDetail"];
type UserProfileLayout = components["schemas"]["UserProfileLayout"];
type UserProfileSectionLayout = components["schemas"]["UserProfileSectionLayout"];
type UserProfileUpdatePayload = components["schemas"]["UserProfileUpdatePayload"];

interface Props {
    /**
     * Username or encoded user id from the /profile/:identifier route.
     * Id URLs survive username changes; they canonicalize to the username.
     */
    identifier: string;
}

const props = defineProps<Props>();

/** Shared drag group, so a section can be dropped into either column. */
const SECTION_DRAG_GROUP = { name: "profile-sections" };

/** Column counts the owner can pick between. */
const COLUMN_CHOICES: ProfileColumn[] = [1, MAX_PROFILE_COLUMNS];

const userStore = useUserStore();
const { currentUser } = storeToRefs(userStore);
const { config, isConfigLoaded } = useConfig(true);
const router = useRouter();

const loading = ref(true);
const notFound = ref(false);
const profile = ref<(PublicUserProfile & Partial<UserProfileDetail>) | null>(null);
/** The owner previewing their page exactly as a visitor sees it. */
const publicPreview = ref(false);
/**
 * The owner opted into editing their identity card. Section controls stay
 * available throughout; only the profile column is gated, the way GitHub
 * gates its profile sidebar behind "Edit profile".
 */
const identityEditRequested = ref(false);
/**
 * Identity edits are buffered while the card is open and committed as one
 * request on Save, so Cancel can discard them. Section controls outside the
 * card still persist immediately.
 */
const identityDraft = ref<Partial<UserProfileUpdatePayload>>({});
/** Which sections reported whether they have published items, keyed by section key. */
const sectionHasContent = ref<Record<string, boolean>>({});
/**
 * The item being previewed, page-level: one modal for the whole page — a
 * per-card modal would be unmounted mid-preview when a section drag
 * re-renders the card subtrees.
 */
const previewTarget = ref<{ definition: ProfileSectionDefinition; item: ProfileListItem } | null>(null);
const previewShown = ref(false);
/** Monotonic guard so a stale response never overwrites a newer load. */
let loadSeq = 0;
/** Serializes saves so read-modify-write fields cannot clobber each other. */
let pendingSave: Promise<unknown> = Promise.resolve();

const userId = computed(() =>
    currentUser.value && "id" in currentUser.value ? (currentUser.value.id as string) : undefined,
);
/** The identifier may be the owner's username or their encoded user id. */
const isOwner = computed(
    () =>
        currentUser.value !== null &&
        "username" in currentUser.value &&
        (currentUser.value.username === props.identifier || userId.value === props.identifier),
);
/**
 * Username for section fetchers (they build `user:'<name>'` filters, which an
 * encoded id would silently turn into zero matches); the loaded profile is
 * authoritative, the route param only stands in before the first load.
 */
const resolvedUsername = computed(() => profile.value?.username ?? props.identifier);
/** Owner mode needs the id for the self-scoped API, not just a username match. */
const ownerMode = computed(() => isOwner.value && userId.value !== undefined && profile.value !== null);
/** Editing affordances are hidden while the owner previews the public view. */
const editing = computed(() => ownerMode.value && !publicPreview.value);
/** The identity card additionally waits for the owner to click "Edit profile". */
const editingIdentity = computed(() => editing.value && identityEditRequested.value);
/** The identity card renders the buffered edits while they are unsaved. */
const identityProfile = computed(() => (profile.value ? { ...profile.value, ...identityDraft.value } : null));
/** Visitor rules apply to real visitors and to the owner's public preview. */
const asVisitor = computed(() => !ownerMode.value || publicPreview.value);

const isUnpublished = computed(() => ownerMode.value && profile.value?.published === false);

const maxSectionItems = computed(() =>
    isConfigLoaded.value ? (config.value.user_profile_max_section_items ?? 20) : 20,
);
const maxLinks = computed(() => (isConfigLoaded.value ? (config.value.user_profile_max_links ?? 10) : 10));
/** The tools slider is additionally capped by the public starred-tools limit. */
const maxStarredTools = computed(() =>
    Math.min(maxSectionItems.value, isConfigLoaded.value ? (config.value.user_profile_max_starred_tools ?? 50) : 50),
);

const layout = computed<UserProfileLayout>(() => profile.value?.layout ?? {});

const sectionOrder = computed(() => {
    const stored = (layout.value.section_order ?? []).filter((key) => DEFAULT_SECTION_ORDER.includes(key));
    const missing = DEFAULT_SECTION_ORDER.filter((key) => !stored.includes(key));
    return [...stored, ...missing];
});

/** How many content columns the page renders; one until the owner asks for two. */
const columnCount = computed<ProfileColumn>(() =>
    layout.value.columns === MAX_PROFILE_COLUMNS ? MAX_PROFILE_COLUMNS : DEFAULT_PROFILE_COLUMNS,
);

/** The columns that actually render, so the template never has to branch on the count. */
const columns = computed<ProfileColumn[]>(() =>
    columnCount.value === MAX_PROFILE_COLUMNS ? [1, MAX_PROFILE_COLUMNS] : [DEFAULT_PROFILE_COLUMNS],
);

/**
 * Column a section renders in: the owner's choice, else the section's own
 * default. A page folded back to one column collapses every section into it
 * without discarding the stored assignment, so widening restores the layout.
 */
function columnFor(key: string): ProfileColumn {
    if (columnCount.value === 1) {
        return 1;
    }
    const stored = sectionLayout(key)?.column;
    if (stored === 1 || stored === MAX_PROFILE_COLUMNS) {
        return stored;
    }
    return key === TOOLS_SECTION_KEY ? TOOLS_SECTION_DEFAULT_COLUMN : definitionFor(key).defaultColumn;
}

function orderedKeysForColumn(column: ProfileColumn) {
    return sectionOrder.value.filter((key) => columnFor(key) === column && (!asVisitor.value || sectionVisible(key)));
}

/**
 * Commit a column's section list after a drag. A cross-column drop fires this
 * for both lists; writing the column onto every key of the list that changed
 * is idempotent, so the two saves converge on the same layout either way.
 */
function setSectionsForColumn(column: ProfileColumn, reordered: string[]) {
    const sections = { ...layout.value.sections };
    for (const key of reordered) {
        sections[key] = { ...sections[key], column };
    }
    const others = columns.value.filter((other) => other !== column).flatMap((other) => orderedKeysForColumn(other));
    const section_order = column === 1 ? [...reordered, ...others] : [...others, ...reordered];
    // The source list commits before the target list has taken the section, so
    // a key in flight belongs to neither: keep it rather than dropping it from
    // the order and letting it snap back to its default position.
    const inFlight = sectionOrder.value.filter((key) => !section_order.includes(key));
    saveLayout({ section_order: [...section_order, ...inFlight], sections });
}

/** Every section key on the page, in column order. */
const visibleSectionKeys = computed(() => columns.value.flatMap((column) => orderedKeysForColumn(column)));

function setColumnCount(count: ProfileColumn) {
    saveLayout({ columns: count });
}

/**
 * Whether the readme renders for the current viewer. The server already gates
 * the public payload; the owner's payload additionally carries blocked states
 * (unpublished, deleted), which the owner's public preview must hide to stay
 * faithful to what visitors see.
 */
const readmeVisible = computed(() => {
    const readme = profile.value?.readme_page;
    if (!readme) {
        return false;
    }
    if (asVisitor.value && "published" in readme) {
        return readme.published === true && readme.deleted !== true;
    }
    return true;
});

/** Whether every section of a column reported that it has no items to show. */
function columnEmpty(keys: string[]) {
    return keys.every((key) => sectionHasContent.value[key] === false);
}

/** The page has nothing to show at all: no readme, and every section empty. */
const pageEmpty = computed(() => !readmeVisible.value && columnEmpty(visibleSectionKeys.value));

/** Visitors get the identity centered once the page turns out to be empty. */
const soloIdentity = computed(() => asVisitor.value && pageEmpty.value);

/** The owner's empty page gets the routes that fill it, not the visitor's quiet line. */
const ownerPageEmpty = computed(() => editing.value && pageEmpty.value);

/** Name the empty-page line addresses; the username stands in until a display name is set. */
const displayLabel = computed(() => profile.value?.display_name || profile.value?.username || props.identifier);

/** Collapse the second column for visitors once all of its sections reported empty, freeing the space. */
const secondColumnEmpty = computed(() => asVisitor.value && columnEmpty(orderedKeysForColumn(MAX_PROFILE_COLUMNS)));

/**
 * The first column renders nothing — every section there is hidden or empty —
 * while the second still has content, so it needs a placeholder rather than a
 * blank half page. A visible readme is content above both columns.
 */
const firstColumnEmpty = computed(
    () => asVisitor.value && !readmeVisible.value && !pageEmpty.value && columnEmpty(orderedKeysForColumn(1)),
);

function definitionFor(key: string): ProfileSectionDefinition {
    // every key rendered by the columns comes from PROFILE_SECTIONS
    return PROFILE_SECTIONS.find((section) => section.key === key) as ProfileSectionDefinition;
}

function sectionVisible(key: string) {
    return profile.value?.visible_sections?.[key] ?? true;
}

function sectionLayout(key: string): UserProfileSectionLayout | undefined {
    return layout.value.sections?.[key];
}

/** Identifier the owner view was already attempted for; stops retry loops when it errors. */
let triedOwnFor: string | null = null;

/** Only the owner detail view carries `published`. */
function hasOwnerView() {
    const current = profile.value;
    return current !== null && current.published !== undefined;
}

async function load() {
    const seq = ++loadSeq;
    loading.value = true;
    notFound.value = false;
    profile.value = null;
    sectionHasContent.value = {};
    const useOwnView = isOwner.value && !!userId.value;
    if (useOwnView) {
        triedOwnFor = props.identifier;
    }
    try {
        if (useOwnView) {
            await loadOwn(seq);
        } else {
            await loadPublic(seq);
        }
    } finally {
        if (seq === loadSeq) {
            loading.value = false;
            canonicalizeUrl();
            // The user store may have hydrated while the public load was in
            // flight (including a 404 for the owner's unpublished page);
            // switch to the owner view once — never loop when it errors too.
            if (isOwner.value && userId.value && !hasOwnerView() && triedOwnFor !== props.identifier) {
                load();
            }
        }
    }
}

/** An id URL is only ever transient: replace it with the username URL. */
function canonicalizeUrl() {
    const username = profile.value?.username;
    if (username && username !== props.identifier) {
        router.replace(`/profile/${username}`);
    }
}

/** The owner sees their page even before it is published. */
async function loadOwn(seq: number) {
    const { data, error } = await GalaxyApi().GET("/api/users/{user_id}/profile", {
        params: { path: { user_id: userId.value as string } },
    });

    // Ignore responses that arrive after a newer load started.
    if (seq !== loadSeq) {
        return;
    }

    if (error) {
        notFound.value = true;
        return;
    }

    profile.value = { ...data, username: data.username ?? props.identifier };
}

async function loadPublic(seq: number) {
    const { data, error } = await GalaxyApi().GET("/api/profiles/{user_identifier}", {
        params: { path: { user_identifier: props.identifier } },
    });

    if (seq !== loadSeq) {
        return;
    }

    if (error) {
        notFound.value = true;
        return;
    }

    profile.value = data;
}

/**
 * Persist changed fields; resolves to a display-ready error message or null.
 * Fields apply to the local state immediately and saves are queued, so rapid
 * successive edits cannot clobber each other or snap back while in flight.
 */
async function saveFields(fields: Partial<UserProfileUpdatePayload>): Promise<string | null> {
    if (!userId.value || !profile.value) {
        return null;
    }
    profile.value = { ...profile.value, ...(fields as Partial<PublicUserProfile>) };
    const request = pendingSave.then(async () => {
        const { error } = await GalaxyApi().PUT("/api/users/{user_id}/profile", {
            params: { path: { user_id: userId.value as string } },
            // the endpoint only modifies the fields present in the body, so a
            // partial payload is valid even though `published` is typed required
            body: fields as UserProfileUpdatePayload,
        });
        return error;
    });
    pendingSave = request.catch(() => undefined);
    const error = await request;

    if (error) {
        const message = validationErrorMessage(error);
        Toast.error(message);
        // Resync: the optimistic state no longer matches the server.
        load();
        return message;
    }
    return null;
}

function saveLayout(changes: Partial<UserProfileLayout>) {
    saveFields({ layout: { ...layout.value, ...changes } });
}

function onSectionLayoutUpdate(key: string, value: UserProfileSectionLayout) {
    saveLayout({ sections: { ...layout.value.sections, [key]: value } });
}

function onToggleSection(key: string, value: boolean) {
    const visible_sections = { ...identityProfile.value?.visible_sections, [key]: value };
    // the About eye lives inside the identity card, so it follows Save/Cancel
    if (editingIdentity.value && key === "about") {
        stageIdentityFields({ visible_sections });
        return;
    }
    saveFields({ visible_sections });
}

/** Buffer an identity edit; the card renders it immediately, the server sees it on Save. */
function stageIdentityFields(fields: Partial<UserProfileUpdatePayload>): Promise<string | null> {
    identityDraft.value = { ...identityDraft.value, ...fields };
    return Promise.resolve(null);
}

async function saveIdentity() {
    const fields = identityDraft.value;
    identityEditRequested.value = false;
    identityDraft.value = {};
    if (Object.keys(fields).length > 0) {
        await saveFields(fields);
    }
}

function cancelIdentity() {
    identityDraft.value = {};
    identityEditRequested.value = false;
}

function onSectionLoaded(key: string, hasContent: boolean) {
    set(sectionHasContent.value, key, hasContent);
}

function onPreview(key: string, item: ProfileListItem) {
    previewTarget.value = { definition: definitionFor(key), item };
    previewShown.value = true;
}

function publishPage() {
    saveFields({ published: true });
}

/** Persist the picked readme page; reload so the payload's readme_page ref (title, flags) is fresh. */
async function onReadmeUpdate(pageId: string | null) {
    const error = await saveFields({ readme_page_id: pageId });
    if (!error) {
        load();
    }
}

onMounted(load);

watch(
    () => props.identifier,
    (identifier) => {
        // canonicalizing an id URL to the loaded profile's username fires this
        // watch too — the data is already correct, don't refetch and flash
        if (profile.value?.username === identifier) {
            return;
        }
        load();
    },
);

// The user store hydrates asynchronously; when the owner is recognized after
// the initial public load already settled, switch to the owner view.
watch([isOwner, userId], ([owner, id]) => {
    if (owner && id && !loading.value && !hasOwnerView() && triedOwnFor !== props.identifier) {
        load();
    }
});
</script>

<template>
    <!-- bg-white: the reading surface — the page itself is the card -->
    <div class="user-profile-page h-100 overflow-auto p-4 bg-white">
        <div v-if="loading" class="user-profile-state mx-auto">
            <Heading h1 size="lg"><FontAwesomeIcon :icon="faSpinner" spin /> Loading profile</Heading>
        </div>

        <div v-else-if="notFound || !profile" class="user-profile-state mx-auto">
            <Heading h1 size="lg">No public profile</Heading>

            <GAlert variant="info">
                There is no public profile page for this username. The user may not have enabled their page, or the page
                may not exist.
            </GAlert>
        </div>

        <div v-else class="user-profile-body d-flex flex-column">
            <!-- page-wide banners: they span every column so the page state is
                 unmissable and the columns keep their own rhythm -->
            <GAlert v-if="publicPreview" variant="info">
                <div class="user-profile-banner d-flex flex-wrap align-items-center justify-content-between">
                    <span v-localize>This is how visitors see your page.</span>

                    <GButton id="profile-public-view-exit" color="blue" size="small" @click="publicPreview = false">
                        <FontAwesomeIcon :icon="faArrowLeft" />
                        <span v-localize>Back to editing</span>
                    </GButton>
                </div>
            </GAlert>

            <GAlert v-if="isUnpublished && !publicPreview" variant="warning">
                <div class="user-profile-banner d-flex flex-wrap align-items-center justify-content-between">
                    <span v-localize>Your page is not published — only you can see it.</span>

                    <GButton id="profile-publish-now" color="blue" size="small" @click="publishPage">
                        <span v-localize>Publish my page</span>
                    </GButton>
                </div>
            </GAlert>

            <GAlert v-if="editing" v-localize variant="info">
                This is your page as visitors see it. Click any text to edit it, use the eye to hide a section, and drag
                the handles to reorder sections and items.
            </GAlert>

            <div
                class="user-profile-layout d-flex flex-wrap align-items-start"
                :class="{ 'user-profile-layout-solo': soloIdentity }">
                <aside class="user-profile-rail d-flex flex-column">
                    <ProfileIdentity
                        v-if="identityProfile"
                        :editable="editingIdentity"
                        :max-links="maxLinks"
                        :profile="identityProfile"
                        :save="editingIdentity ? stageIdentityFields : undefined"
                        @toggle-about="onToggleSection('about', $event)">
                        <template v-slot:actions>
                            <div v-if="editing" class="user-profile-owner-actions d-flex flex-column align-items-start">
                                <GButton
                                    v-if="!identityEditRequested"
                                    id="profile-edit"
                                    class="w-100"
                                    color="grey"
                                    size="small"
                                    outline
                                    @click="identityEditRequested = true">
                                    <FontAwesomeIcon :icon="faPencilAlt" />
                                    <span v-localize>Edit profile</span>
                                </GButton>

                                <div v-else class="user-profile-edit-actions d-flex w-100">
                                    <GButton
                                        id="profile-edit-save"
                                        class="flex-fill"
                                        color="blue"
                                        size="small"
                                        @click="saveIdentity">
                                        <FontAwesomeIcon :icon="faCheck" />
                                        <span v-localize>Save</span>
                                    </GButton>

                                    <GButton
                                        id="profile-edit-cancel"
                                        class="flex-fill"
                                        color="grey"
                                        size="small"
                                        @click="cancelIdentity">
                                        <FontAwesomeIcon :icon="faTimes" />
                                        <span v-localize>Cancel</span>
                                    </GButton>
                                </div>

                                <GButton
                                    id="profile-public-view"
                                    class="w-100"
                                    color="grey"
                                    size="small"
                                    outline
                                    @click="publicPreview = true">
                                    <FontAwesomeIcon :icon="faEye" />
                                    <span v-localize>Public view</span>
                                </GButton>

                                <div class="user-profile-column-picker d-flex align-items-center">
                                    <span v-localize class="user-profile-column-picker-label">Columns</span>

                                    <GButtonGroup>
                                        <GButton
                                            v-for="count in COLUMN_CHOICES"
                                            :id="`profile-columns-${count}`"
                                            :key="count"
                                            color="grey"
                                            size="small"
                                            outline
                                            :pressed="columnCount === count"
                                            :title="`Show ${count} content column${count > 1 ? 's' : ''}`"
                                            @click="setColumnCount(count)">
                                            {{ count }}
                                        </GButton>
                                    </GButtonGroup>
                                </div>

                                <router-link class="user-profile-settings-link" to="/user/profile-settings">
                                    <FontAwesomeIcon :icon="faCog" />
                                    Page settings
                                </router-link>
                            </div>
                        </template>
                    </ProfileIdentity>

                    <!-- the visitor's version of the empty page: one quiet line
                         under the centered identity, and nothing to act on -->
                    <ProfileEmptyState v-if="soloIdentity" :name="displayLabel" />
                </aside>

                <!-- v-show, not v-if: the cards must mount to fetch and report content,
                 even while the empty-page solo state hides the columns -->
                <main v-show="!soloIdentity" class="user-profile-content flex-column">
                    <!-- above the columns: the readme is set/removed, not
                         reordered, eye-toggled, or moved between columns -->
                    <ProfileReadmeCard
                        v-if="readmeVisible || editing"
                        :editable="editing"
                        :readme="profile.readme_page"
                        @update:readme="onReadmeUpdate" />

                    <ProfileEmptyState v-if="ownerPageEmpty" owner />

                    <div class="user-profile-columns d-flex flex-wrap align-items-start">
                        <div
                            v-for="column in columns"
                            v-show="!(column === MAX_PROFILE_COLUMNS && secondColumnEmpty)"
                            :key="column"
                            class="user-profile-column d-flex flex-column">
                            <div
                                v-if="column === 1 && firstColumnEmpty"
                                v-localize
                                class="user-profile-empty d-flex align-items-center justify-content-center text-center font-italic">
                                Nothing shared here yet.
                            </div>

                            <!-- `:value`/`@input` rather than `v-model`: the list
                                 for a column comes from a function, which is not
                                 a writable expression -->
                            <draggable
                                class="user-profile-sections d-flex flex-column"
                                :disabled="!editing"
                                :force-fallback="true"
                                ghost-class="user-profile-section-ghost"
                                :group="SECTION_DRAG_GROUP"
                                handle=".profile-section-drag-handle"
                                :value="orderedKeysForColumn(column)"
                                @input="setSectionsForColumn(column, $event)">
                                <template v-for="key in orderedKeysForColumn(column)">
                                    <ProfileToolsCard
                                        v-if="key === TOOLS_SECTION_KEY"
                                        :key="key"
                                        :editable="editing"
                                        :layout="sectionLayout(key)"
                                        :max-items="maxStarredTools"
                                        :tools="profile.starred_tools ?? []"
                                        :visible="sectionVisible(key)"
                                        @loaded="onSectionLoaded(key, $event)"
                                        @toggle-visible="onToggleSection(key, $event)"
                                        @update:layout="onSectionLayoutUpdate(key, $event)" />

                                    <ProfileListCard
                                        v-else
                                        :key="key"
                                        :definition="definitionFor(key)"
                                        :editable="editing"
                                        :layout="sectionLayout(key)"
                                        :max-items="maxSectionItems"
                                        :username="resolvedUsername"
                                        :visible="sectionVisible(key)"
                                        @loaded="onSectionLoaded(key, $event)"
                                        @preview="onPreview(key, $event)"
                                        @toggle-visible="onToggleSection(key, $event)"
                                        @update:layout="onSectionLayoutUpdate(key, $event)" />
                                </template>
                            </draggable>
                        </div>
                    </div>
                </main>
            </div>

            <ProfileItemPreviewModal
                :definition="previewTarget?.definition"
                :item="previewTarget?.item"
                :show.sync="previewShown" />
        </div>
    </div>
</template>

<style scoped lang="scss">
@import "@/style/scss/theme/blue.scss";

.user-profile-state {
    max-width: 720px;
}

.user-profile-body {
    gap: 1rem;
}

.user-profile-banner {
    gap: 1rem;
}

.user-profile-layout {
    // Columns wrap instead of squeezing: the page renders inside the center
    // panel, whose width varies with the activity bar and history panel, so
    // flex-basis + wrap adapts without viewport-based guesses.
    gap: 2rem;

    &.user-profile-layout-solo {
        justify-content: center;

        .user-profile-rail {
            flex: 0 1 420px;
            max-width: 420px;
        }
    }

    // No max-widths: a column that wraps onto its own row fills that row
    // instead of leaving dead space beside it. The grow ratios keep the
    // proportions while the rail and the content area share a row.
    .user-profile-rail {
        flex: 1 1 260px;
        min-width: 0;
        gap: 1rem;
    }

    .user-profile-content {
        // `display` stays custom: `d-flex` is `!important` and would beat the
        // inline `display: none` that `v-show` sets on this element.
        display: flex;
        flex: 4 1 380px;
        min-width: 0;
        gap: 1.5rem;
    }

    .user-profile-columns {
        gap: 1.5rem;

        // One column fills the content area; two share it evenly. The basis is
        // low enough that both still fit beside the identity rail in a center
        // panel flanked by the activity bar and the history panel, and they
        // stack instead of shrinking further below that.
        .user-profile-column {
            flex: 1 1 240px;
            min-width: 0;
            gap: 1.5rem;
        }
    }

    .user-profile-sections {
        gap: 1.5rem;
    }

    .user-profile-empty {
        min-height: 12rem;
        opacity: 0.6;
    }

    .user-profile-section-ghost {
        opacity: 0.4;
    }

    .user-profile-owner-actions {
        gap: 0.5rem;
    }

    .user-profile-edit-actions {
        gap: 0.5rem;
    }

    .user-profile-column-picker {
        gap: 0.5rem;

        .user-profile-column-picker-label {
            font-size: $font-size-base * 0.9;
            opacity: 0.7;
        }
    }

    .user-profile-settings-link {
        font-size: $font-size-base * 0.95;
        cursor: pointer;
    }
}
</style>
