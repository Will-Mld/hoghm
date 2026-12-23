package dev.hoghm.idea.core;

import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/** Deduplicates notifications by run and item identity, including gate round. */
public final class NoticeTracker {
    private final Set<String> seen=ConcurrentHashMap.newKeySet();
    public boolean item(String run,Model.Item item,boolean alive) {
        return alive && TurnRules.urgent(item) && seen.add(run+"\0"+item.key());
    }
    public boolean ended(String run) { return seen.add(run+"\0$end"); }
}
