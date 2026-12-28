package dev.hoghm.idea;

import com.google.gson.JsonObject;
import java.nio.file.Path;

/** What IDEA knows about the code. There is one only where the language plugin is on: see hoghm-java.xml. */
interface CodeIndex {
    /** The method with this full name in this folder, and all places that call it. A name that is not there: {ok: false, why}. Not on the UI thread. */
    JsonObject callers(String name,Path folder);

    static JsonObject no(String why) {
        JsonObject o=new JsonObject();
        o.addProperty("ok",false);
        o.addProperty("why",why);
        return o;
    }
}
