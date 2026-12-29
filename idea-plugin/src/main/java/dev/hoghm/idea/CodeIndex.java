package dev.hoghm.idea;

import com.google.gson.JsonObject;
import java.nio.file.Path;
import java.util.List;

/** What IDEA knows about the code. There is one only where the language plugin is on: see hoghm-java.xml. */
interface CodeIndex {
    /** The methods and fields that are different from the files in 'before' (or named), and all places that use them. Not on the UI thread.
     *  {ok: false, why} or {ok, ide, java, members: [{name, file, line, code, what}], changedNames, places: [{name, file, line, code, test, of, usedBy}]} */
    JsonObject concerned(Path before,List<String> files,List<String> names,Path folder);

    static JsonObject no(String why) {
        JsonObject o=new JsonObject();
        o.addProperty("ok",false);
        o.addProperty("why",why);
        return o;
    }
}
