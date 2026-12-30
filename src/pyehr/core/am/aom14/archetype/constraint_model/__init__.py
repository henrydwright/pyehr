from abc import abstractmethod
from typing import Optional, Union
import warnings
import xml.etree.ElementTree as ET
from copy import deepcopy, copy

import numpy as np

from pyehr.core.am.aom14.archetype.assertion import Assertion
from pyehr.core.am.aom14.archetype.constraint_model.external_reference import ConcreteTypeUnsupportedError, IArchetypeRetriever, IConstraintResolver, TerminologyUnsupportedError
from pyehr.core.am.aom14.archetype.constraint_model.primitive import CBoolean, CDate, CDateTime, CDuration, CInteger, CPrimitive, CReal, CString, CTime
from pyehr.core.am.aom14.archetype.ontology import ArchetypeOntology, ArchetypeTerm, CodeDefinitionSet, TermBindingSet
from pyehr.core.base.base_types.identification import ArchetypeID, TemplateID, TerminologyID
from pyehr.core.base.foundation_types.any import AnyClass
from pyehr.core.base.foundation_types.interval import Cardinality, Interval, MultiplicityInterval, ProperInterval
from pyehr.core.base.foundation_types.primitive_types import Uri
from pyehr.core.base.foundation_types.structure import is_equal_value
from pyehr.core.base.foundation_types.terminology import TerminologyCode
from pyehr.core.its.json_path_utils import json_has_path
from pyehr.core.its.xml import IXMLSupport, get_pyehr_type_from_element
from pyehr.core.rm.common.archetyped import Archetyped, Locatable, PyehrInternalPathPredicateType, PyehrInternalProcessedPath
from pyehr.core.rm.data_types.basic import DVState
from pyehr.core.rm.data_types.quantity import DVOrdinal, DVQuantity
from pyehr.core.rm.data_types.text import CodePhrase

__all__ = ['ArchetypeConstraint', 'CObject', 'CDefinedObject', 'CAttribute', 'CSingleAttribute', 'CMultipleAttribute', 'CComplexObject', 'CPrimitiveObject', 'CDomainType', 'CCodePhrase', 'CReferenceObject', 'ArchetypeSlot', 'ArchetypeInternalRef', 'ConstraintRef', 'CArchetypeRoot', 'CDomainPlaceholder', 'CQuantityItem', 'CDVQuantity', 'CDVOrdinal', 'AMState', 'AMTransition', 'AMNonTerminalState', 'AMTerminalState', 'AMStateMachine', 'CDVState']


# TODO: implement tests for member methods

class ExternalConstraintNotVerifiedWarning(UserWarning):
    """Raised when an external constraint (ARCHETYPE_SLOT or CONSTRAINT_REF)
    cannot be fully verified."""
    pass

class ArchetypeConstraint(AnyClass, IXMLSupport):
    """Archetype equivalent to LOCATABLE class in openEHR Common reference model. 
    Defines common constraints for any inheritor of LOCATABLE in any reference 
    model."""

    _parent: Optional['ArchetypeConstraint']
    """Parent ARCHETYPE_CONSTRAINT object of this ARCHETYPE_CONSTRAINT or None if root-level"""

    _parent_container_attribute_name: Optional[str]
    """The attribute within which this ARCHETYPE_CONSTRAINT is stored in its parent (e.g. 'children' for a child of C_ATTRIBUTE)"""

    _list_index: Optional[int]
    """The index of this item within a parent list, if it is in one"""

    @abstractmethod
    def __init__(self,
                 parent: Optional['ArchetypeConstraint'] = None,
                 parent_container_attribute_name: Optional[str] = None,
                 list_index: Optional[int] = None,
                 **kwargs):
        # n.b this logic is implemented in the same way as in PATHABLE so try
        #      to remember to copy any code changes from there, into here...
        self._parent = parent
        self._parent_container_attribute_name = parent_container_attribute_name
        self._list_index = list_index
        super().__init__(**kwargs)

    @abstractmethod
    def is_subset_of(self, other: 'ArchetypeConstraint') -> bool:
        """True if constraints represented by this node, ignoring any sub-parts, 
        are narrower or the same as other. Typically used during validation of 
        special-ised archetype nodes."""
        pass

    @abstractmethod
    def is_valid(self) -> bool:
        pass

    def path(self) -> str:
        """Path of this node relative to root of archetype."""
        if self._parent is None:
            return "/definition"
        else:
            parent_path = self._parent.path()
            plural = self._list_index is not None
            pred = f"[{self._list_index}]" if plural else ""
            if parent_path == "/":
                return parent_path + f"{self._parent_container_attribute_name}{pred}"
            else:
                return parent_path + f"/{self._parent_container_attribute_name}{pred}"

    @abstractmethod
    def _path_eval(self, path: PyehrInternalProcessedPath, check_only: bool, root: 'ArchetypeConstraint') -> Union[bool, 'ArchetypeConstraint']:
        pass

    def has_path(self, a_path: str) -> bool:
        """True if the relative path `a_path` exists at this node."""
        if a_path != "" and a_path[0] == "/":
            a_path = a_path[1:]
        return self._path_eval(PyehrInternalProcessedPath(a_path), True, self)

    def constraint_at_path(self, a_path: str) -> 'ArchetypeConstraint':
        """Returns the archetype constraint node at the given path"""
        if a_path != "" and a_path[0] == "/":
            a_path = a_path[1:]
        return self._path_eval(PyehrInternalProcessedPath(a_path), False, self)
    
class CObject(ArchetypeConstraint):
    """Abstract model of constraint on any kind of object node."""
    
    rm_type_name: str
    """Reference model type that this node corresponds to."""

    occurrences: Interval[np.int32]
    """Occurrences of this object node in the data, under the owning attribute. 
    Upper limit can only be greater than 1 if owning attribute has a cardinality 
    of more than 1)."""

    node_id: str
    """Semantic identifier of this node, used to dis-tinguish sibling nodes. All 
    nodes must have a node_id; for nodes under a container C_ATTRIBUTE, the id 
    must be an id-code must be defined in the archetype terminolo-gy. For valid 
    structures, all node ids are id-codes. For C_PRIMITIVE_OBJECTs, it will have 
    the special value Primitive_node_id."""

    @abstractmethod
    def __init__(self,
                 rm_type_name: str,
                 occurrences: Interval[np.int32],
                 node_id: str,
                parent: Optional['ArchetypeConstraint'] = None,
                parent_container_attribute_name: Optional[str] = None,
                list_index: Optional[int] = None,
                **kwargs):
        self.rm_type_name = rm_type_name
        self.occurrences = occurrences
        self.node_id = node_id
        super().__init__(parent, parent_container_attribute_name, list_index, **kwargs)

    @abstractmethod
    def is_equal(self, other: 'CObject'):
        return (type(self) == type(other) and
                self.rm_type_name == other.rm_type_name and
                self.node_id == other.node_id and
                is_equal_value(self.occurrences, other.occurrences))
    
    @abstractmethod
    def as_json(self):
        return {
            "rm_type_name": self.rm_type_name,
            "occurrences": self.occurrences.as_json(),
            "node_id": self.node_id
        }
    
    @abstractmethod
    def as_xml(self, root_tag = None):
        # https://specifications.openehr.org/releases/ITS-XML/Release-1.0.2/components/ALL/Archetype.xsd
        tag = "c_object" if root_tag is None else root_tag
        root = ET.Element(tag)
        rm_typ = ET.Element("rm_type_name")
        rm_typ.text = self.rm_type_name
        root.append(rm_typ)

        root.append(self.occurrences.as_xml("occurrences"))

        nod = ET.Element("node_id")
        nod.text = self.node_id
        root.append(nod)

        return root
    
    def from_xml(root: ET.Element, **kwargs):
        typ = get_pyehr_type_from_element(root)
        if typ is None:
            raise RuntimeError("Cannot parse C_OBJECT based element as type was ambiguous")
        elif typ == "C_COMPLEX_OBJECT":
            return CComplexObject.from_xml(root, **kwargs)
        elif typ == "C_CODE_PHRASE":
            return CCodePhrase.from_xml(root, **kwargs)
        elif typ == "ARCHETYPE_SLOT":
            return ArchetypeSlot.from_xml(root, **kwargs)
        elif typ == "C_ARCHETYPE_ROOT":
            return CArchetypeRoot.from_xml(root, **kwargs)
        elif typ == "C_PRIMITIVE_OBJECT":
            return CPrimitiveObject.from_xml(root, **kwargs)
        elif typ == "C_DV_QUANTITY":
            return CDVQuantity.from_xml(root, **kwargs)
        elif typ == "C_DV_ORDINAL":
            return CDVOrdinal.from_xml(root, **kwargs)
        elif typ == "C_DV_STATE":
            return CDVState.from_xml(root, **kwargs)
        elif typ == "ARCHETYPE_INTERNAL_REF":
            return ArchetypeInternalRef.from_xml(root, **kwargs)
        elif typ == "CONSTRAINT_REF":
            return ConstraintRef.from_xml(root, **kwargs)
        elif typ == "ARCHETYPE_SLOT":
            return ArchetypeSlot.from_xml(root, **kwargs)
        elif typ == "ARCHETYPE_INTERNAL_REF":
            return ArchetypeInternalRef.from_xml(root, **kwargs)
        elif typ == "C_CODE_REFERENCE":
            return CCodeReference.from_xml(root, **kwargs)
        else:
            raise RuntimeError(f"Cannot parse C_OBJECT based element as given type \'{typ}\' was not a sub-type of C_OBJECT")
    
    def extract_xml_elements(root: ET.Element, **kwargs) -> tuple[str, Interval[np.int32], str]:
        rm_typ = root.findtext("./rm_type_name")
        occ = Interval.from_xml(root.find("./occurrences"), np.int32)
        nod = root.findtext("./node_id")
        return (rm_typ, occ, nod)
    
    def is_subset_of(self, other):
        raise NotImplementedError()
    
    def is_valid(self):
        raise NotImplementedError()

    def _path_eval(self, path: PyehrInternalProcessedPath, check_only, root):
        if path.is_self_path():
            return self
        else:
            raise NotImplementedError()
    
class CDefinedObject(CObject):
    """Abstract parent type of C_OBJECT subtypes that are defined by value, i.e. 
    whose definitions are actually in the archetype rather than being by reference."""

    assumed_value: Optional[AnyClass]
    """Value to be assumed if none sent in data."""

    @abstractmethod
    def __init__(self,
                rm_type_name: str,
                occurrences: Interval[np.int32],
                node_id: str,
                assumed_value: Optional[AnyClass] = None,
                parent: Optional['ArchetypeConstraint'] = None,
                parent_container_attribute_name: Optional[str] = None,
                list_index: Optional[int] = None,
                **kwargs):
        self.assumed_value = assumed_value
        super().__init__(rm_type_name, occurrences, node_id, parent, parent_container_attribute_name, list_index, **kwargs)

    @abstractmethod
    def as_xml(self, root_tag=None):
        # https://specifications.openehr.org/releases/ITS-XML/Release-1.0.2/components/ALL/Archetype.xsd
        tag = "c_defined_object" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        if self.assumed_value is not None and isinstance(self.assumed_value, IXMLSupport):
            sup.append(self.assumed_value.as_xml("assumed_value"))
        return sup

    @abstractmethod
    def as_json(self):
        draft = super().as_json()
        if self.assumed_value is not None:
            draft["assumed_value"] = self.assumed_value.as_json()
        return draft
    
    @abstractmethod
    def is_equal(self, other: 'CDefinedObject'):
        return (super().is_equal(other) and
                is_equal_value(self.assumed_value, other.assumed_value))

    @abstractmethod
    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None) -> bool:
        """True if a_value is valid with respect to constraint expressed in concrete 
        instance of this type."""
        from pyehr.types import get_openehr_type_str
        if a_value is None:
            return True
        
        typ = get_openehr_type_str(a_value)
        if (typ != self.rm_type_name 
            and not ((typ == "STRING" and self.rm_type_name == "DATE") or 
                     (typ == "STRING" and self.rm_type_name == "DATE_TIME") or 
                     (typ == "STRING" and self.rm_type_name == "TIME") or 
                     (typ == "STRING" and self.rm_type_name == "DURATION") or
                     (typ == "POINT_EVENT" and self.rm_type_name == "EVENT") or
                     (typ == "INTERVAL_EVENT" and self.rm_type_name == "EVENT"))):
            
            # TODO: allow for sub typing here beyond the EVENT -> POINT_EVENT, INTERVAL_EVENT
            # exceptions above allow for C_DATE, C_TIME or C_DATE_TIME constraints on DV_DATE/value, DV_TIME/value and DV_DATE_TIME/value which are actually strings but this is allowed
            if raise_exceptions:
                raise ValueError(f"{self.node_id}: expected rm_type_name of {self.rm_type_name} but found {typ}")
            return False

        if self.node_id != "":
            if isinstance(a_value, Locatable):
                if isinstance(self, CArchetypeRoot):
                    if self.archetype_id.value != a_value.archetype_node_id:
                        if raise_exceptions:
                            raise ValueError(f"{self.archetype_id.value} (ROOT): expected node_id of {self.archetype_id.value} but found {a_value.archetype_node_id}")
                        return False
                elif self.node_id != a_value.archetype_node_id:
                    if raise_exceptions:
                        raise ValueError(f"{self.node_id}: expected node_id of {self.node_id} but found {a_value.archetype_node_id}")
                    return False

        return True

    @abstractmethod
    def prototype_value(self) -> AnyClass:
        """Generate a prototype value from this constraint object."""
        pass

    @abstractmethod
    def unfilled_json(self, include_optional_elements=True, root=None) -> dict:
        """Generate an ITS JSON dict with empty values for all required primitive values.
        
        For example, doing this on an otherwise unconstrained CodePhrase would result in the following
        invalid (due to the blanks), but with blanks ready to fill, ITS(ish) JSON:
        ```
        {
            '_type': 'CODE_PHRASE',
            'terminology_id': {
                'value': '',
                '_type': 'TERMINOLOGY_ID'
            },
            'code_string': ''
        }
        ```
        
        :param include_optional_elements: (Optional) By default unfilled includes all the optional elements, but this
                                          may not be desirable in some circumstances (e.g. if getting an unfilled json for
                                          an RM prototype class)"""
        pass

    def has_assumed_value(self) -> bool:
        """True if there is an assumed value."""
        return self.assumed_value is not None

    @abstractmethod
    def default_value(self) -> Optional[AnyClass]:
        """Generate a default value from this constraint object."""
        pass

    @abstractmethod
    def any_allowed(self) -> bool:
        """True if any value of the reference model type being constrained is 
        allowed. Redefine in descendants."""
        pass

class CAttribute(ArchetypeConstraint):
    """Abstract model of constraint on any kind of attribute node."""

    rm_attribute_name: str
    """Reference model attribute within the enclosing type represented by a C_OBJECT."""

    existence: Interval[np.int32]
    """Constraint on every attribute, regardless of whether it is singular or of 
    a container type, which indicates whether its target object exists or not 
    (i.e. is mandatory or not)."""

    children: Optional[list[CObject]]
    """Child C_OBJECT nodes. Each such node represents a constraint on the type 
    of this attribute in its reference model. Multiples occur both for multiple 
    items in the case of container attributes, and alternatives in the case of 
    singular attributes."""

    @abstractmethod
    def __init__(self,
                 rm_attribute_name: str,
                 existence: Interval[np.int32],
                parent: Optional['ArchetypeConstraint'] = None,
                parent_container_attribute_name: Optional[str] = None,
                list_index: Optional[int] = None,
                children: Optional[list[CObject]] = None,
                **kwargs):
        if rm_attribute_name == "":
            raise ValueError("rm_attribute_name cannot be empty (invariant: rm_attribute_name_valid)")
        self.rm_attribute_name = rm_attribute_name
        if existence.lower < 0:
            raise ValueError("existence.lower must be >= 0 (invariant: existence_set)")
        if existence.upper > 1:
            raise ValueError("existence.upper must be <= 1 (invariant: existence_set)")
        self.existence = existence
        self.children = children
        super().__init__(parent, parent_container_attribute_name, list_index, **kwargs)

    def any_allowed(self) -> bool:
        """True if any value (i.e. instance) of the reference model attribute represented by this C_ATTIRBUTE is allowed."""
        return (self.children is None or len(self.children) == 0)
    
    @abstractmethod
    def is_equal(self, other: 'CAttribute'):
        return (
            type(self) == type(other) and
            is_equal_value(self.rm_attribute_name, other.rm_attribute_name) and
            is_equal_value(self.existence, other.existence) and
            is_equal_value(self.children, other.children)
        )
    
    @abstractmethod
    def as_json(self):
        draft = {
            "rm_attribute_name": self.rm_attribute_name,
            "existence": self.existence.as_json()
        }
        if self.children is not None:
            draft["children"] = [child.as_json() for child in self.children]
        return draft

    @abstractmethod
    def as_xml(self, root_tag = None):
        # https://specifications.openehr.org/releases/ITS-XML/Release-1.0.2/components/ALL/Archetype.xsd
        tag = "c_attribute" if root_tag is None else root_tag
        root = ET.Element(tag)

        rm_attr = ET.Element("rm_attribute_name")
        rm_attr.text = self.rm_attribute_name
        root.append(rm_attr)

        root.append(self.existence.as_xml("existence"))

        if self.children is not None:
            for child in self.children:
                root.append(child.as_xml("children"))

        return root
    
    def from_xml(root, **kwargs):
        typ = get_pyehr_type_from_element(root)
        if typ is None:
            raise RuntimeError("Cannot parse C_ATTRIBUTE based element as type was ambiguous")
        elif typ == "C_SINGLE_ATTRIBUTE":
            return CSingleAttribute.from_xml(root)
        elif typ == "C_MULTIPLE_ATTRIBUTE":
            return CMultipleAttribute.from_xml(root)
        else:
            raise RuntimeError(f"Cannot parse C_ATTRIBUTE based element as given type \'{typ}\' was not a sub-type of C_ATTRIBUTE")
    
    def extract_xml_elements(root: ET.Element, **kwargs) -> tuple[str, Interval, Optional[list[CObject]]]:
        rm_attr = root.findtext("./rm_attribute_name")
        existence = Interval.from_xml(root.find("./existence"), np.int32)
        children_els = root.findall("./children")
        children = None
        if len(children_els) > 0:
            children = []
            for i in range(len(children_els)):
                child_el = children_els[i]
                children.append(CObject.from_xml(child_el))
        
        return (rm_attr, existence, children)
    
    def is_subset_of(self, other):
        raise NotImplementedError()
    
    def is_valid(self):
        raise NotImplementedError()

    def _path_eval(self, path: PyehrInternalProcessedPath, check_only, root):
        if path.is_self_path():
            return self
        
        if path.current_node_attribute != "" and path.current_node_attribute != self.rm_attribute_name:
            raise ValueError(f"Attribute name mismatch in path navigation: \'{path.current_node_attribute}\' != \'{self.rm_attribute_name}\'")

        if path.current_node_predicate is None:
            if path.remaining_path is None:
                return self
            else:
                if self.children is None or len(self.children) == 0:
                    raise ValueError(f"No child existed at {self.rm_attribute_name}")
                return self.children[0]
        else:
            if path.current_node_predicate_type == PyehrInternalPathPredicateType.ARCHETYPE_PATH:
                for child in self.children:
                    if child.node_id == path.current_node_predicate:
                        return child._path_eval(PyehrInternalProcessedPath(path.remaining_path if path.remaining_path is not None else ""), check_only, root)
                raise ValueError(f"No child with node_id {path.current_node_predicate} existed at {self.rm_attribute_name}")
            elif path.current_node_predicate_type == PyehrInternalPathPredicateType.POSITIONAL_PARAMETER:
                if len(self.children) >= (int(path.current_node_predicate) + 1):
                    return self.children[int(path.current_node_predicate)]._path_eval(PyehrInternalProcessedPath(path.remaining_path if path.remaining_path is not None else ""), check_only, root)
                raise ValueError(f"No child at index {path.current_node_predicate} existed at {self.rm_attribute_name}")
            elif path.current_node_predicate_type == PyehrInternalPathPredicateType.ARCHETYPE_ID:
                for child in self.children:
                    if isinstance(child, CArchetypeRoot) and child.archetype_id.value == path.current_node_predicate:
                        return child._path_eval(PyehrInternalProcessedPath(path.remaining_path if path.remaining_path is not None else ""), check_only, root)
                raise ValueError(f"No archetype root child with archetype_id {path.current_node_predicate} existed at {self.rm_attribute_name}")
            else:
                raise ValueError(f"Invalid predicate type of {str(path.current_node_predicate_type)}")

class CSingleAttribute(CAttribute):
    """Concrete model of constraint on a single-valued attribute node. The 
    meaning of the inherited children attribute is that they are alternatives."""

    def __init__(self,
                rm_attribute_name: str,
                existence: Interval[np.int32],
            parent: Optional['ArchetypeConstraint'] = None,
            parent_container_attribute_name: Optional[str] = None,
            list_index: Optional[int] = None,
            children: Optional[list[CObject]] = None,
            **kwargs):
        if children is not None:
            for child in children:
                if child.occurrences.upper_unbounded or child.occurrences.upper > 1:
                    raise ValueError("Every child in children must have child.occurences.upper <= 1 for C_SINGLE_ATTRIBUTE (invariant: members_valid)")
        super().__init__(rm_attribute_name, existence, parent, parent_container_attribute_name, list_index, children, **kwargs)

    def alternatives(self) -> Optional[list[CObject]]:
        """List of alternative constraints for the single child of this attribute 
        within the data."""
        return self.children
    
    def as_json(self):
        draft = super().as_json()
        draft["_type"] = "C_SINGLE_ATTRIBUTE"
        return draft
    
    def as_xml(self, root_tag=None):
        tag = "c_single_attribute" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "C_SINGLE_ATTRIBUTE"
        return sup
    
    def is_equal(self, other):
        return super().is_equal(other)
    
    def from_xml(root, **kwargs) -> 'CSingleAttribute':
        rm_attr, existence, children = CAttribute.extract_xml_elements(root)
        ret = CSingleAttribute(rm_attr, existence, children=children, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))
        
        if ret.children is not None:
            for i in range(len(ret.children)):
                child = ret.children[i]
                child._parent = ret
                child._parent_container_attribute_name = "children"
                child._list_index = i
        return ret

class CMultipleAttribute(CAttribute):
    """Concrete model of constraint on multiply-valued (ie. container) attribute 
    node."""

    cardinality: Cardinality
    """Cardinality of this attribute constraint, if it constraints a container 
    attribute."""

    def __init__(self,
                rm_attribute_name: str,
                existence: Interval[np.int32],
                cardinality: Cardinality,
                parent: Optional['ArchetypeConstraint'] = None,
                parent_container_attribute_name: Optional[str] = None,
                list_index: Optional[int] = None,
                children: Optional[list[CObject]] = None,
                **kwargs):
        self.cardinality = cardinality
        super().__init__(rm_attribute_name, existence, parent, parent_container_attribute_name, list_index, children, **kwargs)

    def members(self) -> Optional[list[CObject]]:
        """List of constraints representing members of the container value of 
        this attribute within the data. Semantics of the uniqueness and ordering 
        of items in the container are given by the cardinality."""
        return self.children
    
    def as_xml(self, root_tag=None):
        tag = "c_multiple_attribute" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        sup.append(self.cardinality.as_xml("cardinality"))
        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "C_MULTIPLE_ATTRIBUTE"
        return sup
    
    def as_json(self):
        draft = super().as_json()
        draft["cardinality"] = self.cardinality.as_json()
        draft["_type"] = "C_MULTIPLE_ATTRIBUTE"
        return draft

    def is_equal(self, other):
        return (super().is_equal(other) and
                is_equal_value(self.cardinality, other.cardinality))
    
    def from_xml(root: ET.Element, **kwargs) -> 'CMultipleAttribute':
        rm_attr, existence, children = CAttribute.extract_xml_elements(root)
        card = Cardinality.from_xml(root.find("./cardinality"))
        ret = CMultipleAttribute(rm_attr, existence, card, children=children, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))
        if ret.children is not None:
            for i in range(len(ret.children)):
                child = ret.children[i]
                child._parent = ret
                child._parent_container_attribute_name = "children"
                child._list_index = i
        return ret
    
# CARDINALITY is implemented elsewhere in rm 1.1.0 so no need to re-implement here

class CComplexObject(CDefinedObject):
    """Constraint on complex objects, i.e. any object that consists of other 
    object constraints."""

    attributes: Optional[list[CAttribute]]
    """List of constraints on attributes of the reference model type represented by this object."""

    def __init__(self,
            rm_type_name: str,
            occurrences: Interval[np.int32],
            node_id: str,
            assumed_value: Optional[AnyClass] = None,
            attributes: Optional[list[CAttribute]] = None,
            parent: Optional['ArchetypeConstraint'] = None,
            parent_container_attribute_name: Optional[str] = None,
            list_index: Optional[int] = None,
            **kwargs):
        self.attributes = attributes
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, parent, parent_container_attribute_name, list_index, **kwargs)

    def is_equal(self, other):
        return (super().is_equal(other) and
            is_equal_value(self.attributes, other.attributes))
    
    def as_json(self):
        draft = super().as_json()
        if self.attributes is not None:
            draft["attributes"] = [attribute.as_json() for attribute in self.attributes]
        draft["_type"] = "C_COMPLEX_OBJECT"
        return draft

    def as_xml(self, root_tag=None):
        tag = "c_complex_object" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        if self.attributes is not None:
            for attr in self.attributes:
                sup.append(attr.as_xml("attributes"))
        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "C_COMPLEX_OBJECT"
        return sup

    def from_xml(root: ET.Element, **kwargs):
        rm_typ, occur, nod = CObject.extract_xml_elements(root)
        attr_els = root.findall("./attributes")
        attrs = None
        if len(attr_els) > 0:
            attrs = []
            for attr_el in attr_els:
                attrs.append(CAttribute.from_xml(attr_el))
        
        ret = CComplexObject(rm_typ, occur, nod, attributes=attrs, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))

        if ret.attributes is not None:
            for i in range(len(ret.attributes)):
                attr = ret.attributes[i]
                attr._parent = ret
                attr._parent_container_attribute_name = "attributes"
                attr._list_index = i
        
        return ret
    
    def any_allowed(self):
        raise NotImplementedError()
    
    def default_value(self):
        raise NotImplementedError()
    
    def prototype_value(self):
        raise NotImplementedError()

    def _path_eval(self, path, check_only, root):
        if path.is_self_path():
            return self

        if self.attributes is None or len(self.attributes) == 0:
            raise ValueError(f"No attribute existed at {self.node_id}")

        for attribute in self.attributes:
            if attribute.rm_attribute_name == path.current_node_attribute:
                return attribute._path_eval(PyehrInternalProcessedPath(f"{f"[{path.current_node_predicate}]/" if path.current_node_predicate is not None else ""}{path.remaining_path if path.remaining_path is not None else ""}"), check_only, root)
        raise ValueError(f"No attribute with name {path.current_node_attribute} existed at {self.node_id}")
    
    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None) :
        if self.node_id != "" and not first_call:
            path += f"[{self.node_id}]"
        if first_call:
            path += "/"
            root = self

        if not super().valid_value(a_value, raise_exceptions=raise_exceptions, path=path, first_call=first_call, root=root, archetype=archetype, arch_svc=arch_svc, cons_svc=cons_svc, template=template):
            return False

        from pyehr.types import get_python_attribute_name

        if self.attributes is not None:
            for attribute in self.attributes:
                concrete = getattr(a_value, get_python_attribute_name(self.rm_type_name, attribute.rm_attribute_name))

                # CHECK: existence
                if attribute.existence.lower == 0 and attribute.existence.upper == 0 and concrete is not None:
                    if raise_exceptions:
                        raise ValueError(f"{path}: attribute \'{attribute.rm_attribute_name}\' is prohibited (existence 0..0) but WAS provided")
                    return False
                if attribute.existence.lower == 1 and attribute.existence.upper == 1 and concrete is None:
                    if raise_exceptions:
                        raise ValueError(f"{path}: attribute \'{attribute.rm_attribute_name}\' is mandatory (existence 1..1) but WAS NOT provided")
                    return False

                if concrete is None:
                    # once existence checked, return True without recursing
                    continue

                # CHECK: cardinality
                if isinstance(attribute, CMultipleAttribute):
                    attr_cardinality = len(concrete)
                    if not attribute.cardinality.interval.has(attr_cardinality):
                        if raise_exceptions:
                            raise ValueError(f"{path}: found {attr_cardinality} items in attribute \'{attribute.rm_attribute_name}\' but expected {str(attribute.cardinality.interval).replace(", ", "..")} (cardinality)")
                        return False

                if attribute.children is not None:
                    occur_dict = {}
                    constraint_dict = {}

                    # build up the occurences constraints we need to check
                    for child in attribute.children:
                        if isinstance(child, CArchetypeRoot):
                            occur_dict[child.archetype_id.value] = child.occurrences
                            constraint_dict[child.archetype_id.value] = child
                        else:
                            occur_dict[child.node_id] = child.occurrences
                            constraint_dict[child.node_id] = child

                    count_dict = {}
                    items_dict = {}

                    # count the number of items with each node ID in the concrete instance
                    if isinstance(attribute, CMultipleAttribute):
                        for item in concrete:
                            if isinstance(item, Locatable):
                                if item.archetype_node_id not in count_dict:
                                    count_dict[item.archetype_node_id] = 0
                                    items_dict[item.archetype_node_id] = []
                                count_dict[item.archetype_node_id] += 1
                                items_dict[item.archetype_node_id].append(item)
                            else:
                                if "" not in count_dict:
                                    count_dict[""] = 0
                                    items_dict[""] = []
                                count_dict[""] += 1
                                items_dict[""].append(item)
                    elif isinstance(attribute, CSingleAttribute):
                        item = concrete
                        if isinstance(item, Locatable):
                            if item.archetype_node_id not in count_dict:
                                count_dict[item.archetype_node_id] = 0
                                items_dict[item.archetype_node_id] = []
                            count_dict[item.archetype_node_id] += 1
                            items_dict[item.archetype_node_id].append(item)
                        else:
                            if "" not in count_dict:
                                count_dict[""] = 0
                                items_dict[""] = []
                            count_dict[""] += 1
                            items_dict[""].append(item)
                    else:
                        raise TypeError(f"Unknown attribute type {str(type(attribute))} encountered whilst checking valid values")

                    # CHECK: occurences
                    for node_id in occur_dict.keys():
                        count = count_dict[node_id] if node_id in count_dict else 0
                        if not occur_dict[node_id].has(count):
                            if raise_exceptions:
                                raise ValueError(f"{path}{("/" if not first_call else "")}{attribute.rm_attribute_name}[{node_id}]: found {count} occurences of {node_id} but expected {str(occur_dict[node_id]).replace(", ", "..")}")
                            return False

                    # recurse for each child
                    for node_id in items_dict.keys():
                        valid = True
                        if node_id in constraint_dict:
                            constraint = constraint_dict[node_id]
                            if isinstance(constraint, CDefinedObject):
                                for concrete_item in items_dict[node_id]:
                                    valid = valid and constraint.valid_value(concrete_item, raise_exceptions, path=path+("/" if not first_call else "")+attribute.rm_attribute_name, first_call=False, root=root, archetype=archetype, arch_svc=arch_svc, cons_svc=cons_svc, template=template)
                                    if valid == False:
                                        return valid
                            elif isinstance(constraint, ArchetypeInternalRef):
                                cons = root.constraint_at_path(constraint.target_path)
                                if not isinstance(cons, CDefinedObject):
                                    raise ValueError(f"{path}: target path \'{constraint.target_path}\' did not point to an C_DEFINED_OBJECT so cannot confirm value valid")

                                for concrete_item in items_dict[node_id]:
                                    valid = valid and cons.valid_value(concrete_item, raise_exceptions, path=path+("/" if not first_call else "")+attribute.rm_attribute_name, first_call=False, root=root, archetype=archetype, arch_svc=arch_svc, cons_svc=cons_svc, template=template)
                                    if valid == False:
                                        return valid
                            elif isinstance(constraint, ArchetypeSlot):
                                for concrete_item in items_dict[node_id]:
                                    valid = valid and constraint.valid_value(concrete_item, raise_exceptions=raise_exceptions, path=path+("/" if not first_call else "")+attribute.rm_attribute_name, first_call=False, root=root, archetype=archetype, arch_svc=arch_svc, cons_svc=cons_svc, template=template)
                                    if valid == False:
                                        return valid
                            elif isinstance(constraint, ConstraintRef):
                                for concrete_item in items_dict[node_id]:
                                    valid = valid and constraint.valid_value(concrete_item, raise_exceptions=raise_exceptions, path=path+("/" if not first_call else "")+attribute.rm_attribute_name, first_call=False, root=root, archetype=archetype, arch_svc=arch_svc, cons_svc=cons_svc, template=template)
                                    if valid == False:
                                        return valid

        return True

    def unfilled_json(self, include_optional_elements=True, root=None):
        if root is None:
            root = self
        d = dict()
        from pyehr.core.am.aom14.archetype.constraint_model.prototypes import OPENEHR_TYPE_TO_PROTOTYPE_MAP
        if self.attributes is None:
            # fill outselves out from the RM if we can
            proto = OPENEHR_TYPE_TO_PROTOTYPE_MAP.get(self.rm_type_name)
            if proto is not None:
                return proto.unfilled_json(include_optional_elements=False, root=root)
        else:
            rm_proto = OPENEHR_TYPE_TO_PROTOTYPE_MAP.get(self.rm_type_name)
            rm_required_attributes = dict() # str -> CAttribute
            if rm_proto is not None and rm_proto.attributes is not None:
                for rm_attr in rm_proto.attributes:
                    if not rm_attr.existence.has(0):
                        # i.e. mandatory
                        rm_required_attributes[rm_attr.rm_attribute_name] = rm_attr

            for attribute in self.attributes:
                if attribute.rm_attribute_name in rm_required_attributes:
                    del rm_required_attributes[attribute.rm_attribute_name]
                
                if attribute.existence.has(0) and not include_optional_elements:
                    # if this attribute is optional, and we're not including optional elements, skip it
                    continue
                if isinstance(attribute, CSingleAttribute):
                    if attribute.children is not None:
                        for child in attribute.children:
                            if isinstance(child, CDefinedObject) or isinstance(child, ArchetypeInternalRef):
                                d[attribute.rm_attribute_name] = child.unfilled_json(include_optional_elements, root=root)
                                break
                else:
                    if attribute.children is not None:
                        lst = []
                        for child in attribute.children:
                            if isinstance(child, CDefinedObject) or isinstance(child, ArchetypeInternalRef):
                                lst.append(child.unfilled_json(include_optional_elements, root=root))
                        d[attribute.rm_attribute_name] = lst

            # add any attributes in the RM but missing from template
            for required_attribute in rm_required_attributes.values():
                if isinstance(required_attribute, CSingleAttribute):
                    if required_attribute.children is not None:
                        for child in required_attribute.children:
                            if isinstance(child, CDefinedObject) or isinstance(child, ArchetypeInternalRef):
                                d[required_attribute.rm_attribute_name] = child.unfilled_json(include_optional_elements=False, root=root)
                                break
                else:
                    if required_attribute.children is not None:
                        lst = []
                        for child in required_attribute.children:
                            if isinstance(child, CDefinedObject) or isinstance(child, ArchetypeInternalRef):
                                lst.append(child.unfilled_json(include_optional_elements=False, root=root))
                        d[required_attribute.rm_attribute_name] = lst

        if self.node_id != "":
            d['archetype_node_id'] = self.node_id
        d['_type'] = self.rm_type_name
        return d


class CPrimitiveObject(CDefinedObject):
    """Constraint on a primitive type."""

    item: Optional[CPrimitive]
    """Object actually defining the constraint."""

    def __init__(self,
        rm_type_name: str,
        occurrences: Interval[np.int32],
        node_id: str,
        item: Optional[CPrimitive] = None,
        assumed_value: Optional[AnyClass] = None,
        parent: Optional['ArchetypeConstraint'] = None,
        parent_container_attribute_name: Optional[str] = None,
        list_index: Optional[int] = None,
        **kwargs):
        self.item = item
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, parent, parent_container_attribute_name, list_index, **kwargs)

    def any_allowed(self):
        return self.item is None
    
    def is_equal(self, other):
        return (super().is_equal(other) and
                is_equal_value(self.item, other.item))
    
    def as_json(self):
        draft = super().as_json()
        if self.item is not None:
            draft["item"] = self.item.as_json()
        draft["_type"] = "C_PRIMITIVE_OBJECT"
        return draft
    
    def as_xml(self, root_tag=None):
        tag = "c_primitive_object" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        if self.item is not None:
            sup.append(self.item.as_xml("item"))
        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "C_PRIMITIVE_OBJECT"
        return sup
    
    def default_value(self):
        raise NotImplementedError()
    
    def prototype_value(self):
        raise NotImplementedError()
    
    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None) :
        if not super().valid_value(a_value, raise_exceptions, path, first_call, root, archetype, arch_svc, cons_svc, template):
            return False

        return self.item.valid_value(a_value, raise_exceptions, path)

    def unfilled_json(self, include_optional_elements=True, root=None):
        return self.item.unfilled_value()
    
    def from_xml(root: ET.Element, **kwargs):
        rm_typ, occur, nod = CObject.extract_xml_elements(root)
        item_el = root.find("./item")
        item = None
        if item_el is not None:
            typ=get_pyehr_type_from_element(item_el)
            if typ == "C_BOOLEAN":
                item = CBoolean.from_xml(item_el)
            elif typ == "C_STRING":
                item = CString.from_xml(item_el)
            elif typ == "C_INTEGER":
                item = CInteger.from_xml(item_el)
            elif typ == "C_REAL":
                item = CReal.from_xml(item_el)
            elif typ == "C_TIME":
                item = CTime.from_xml(item_el)
            elif typ == "C_DATE_TIME":
                item = CDateTime.from_xml(item_el)
            elif typ == "C_DATE":
                item = CDate.from_xml(item_el)
            elif typ == "C_DURATION":
                item = CDuration.from_xml(item_el)
            else:
                warnings.warn(f"Could not parse child type \'{typ}\' of C_PRIMITIVE_OBJECT as type not recognised. Skipping.")

        return CPrimitiveObject(rm_typ, occur, nod, item, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))
    
class CDomainType(CDefinedObject):
    """Abstract parent type of domain-specific constrainer types, to be defined in external packages."""

    @abstractmethod
    def standard_equivalent(self) -> CComplexObject:
        """Standard (i.e. C_OBJECT) form of constraint."""
        pass

    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None) :
        return self.standard_equivalent().valid_value(a_value, raise_exceptions=raise_exceptions, path=path, first_call=first_call, root=root, archetype=archetype, arch_svc=arch_svc, cons_svc=cons_svc, template=template)

    def unfilled_json(self, include_optional_elements=True, root=None):
        return self.standard_equivalent().unfilled_json(include_optional_elements)

class CCodePhrase(CDomainType):
    """C_CODE_PHRASE as defined in OpenehrProfile.xsd"""

    assumed_value: Optional[CodePhrase]

    terminology_id: Optional[TerminologyID]

    code_list: Optional[list[str]]

    def __init__(self,
            rm_type_name: str,
            occurrences: Interval[np.int32],
            node_id: str,
            assumed_value: Optional[CodePhrase] = None,
            terminology_id: Optional[TerminologyID] = None,
            code_list: Optional[list[str]] = None,
            parent: Optional['ArchetypeConstraint'] = None,
            parent_container_attribute_name: Optional[str] = None,
            list_index: Optional[int] = None,
            **kwargs):
        self.terminology_id = terminology_id
        self.code_list = code_list
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, parent, parent_container_attribute_name, list_index, **kwargs)

    def as_xml(self, root_tag=None):
        tag = "c_code_phrase" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        if self.terminology_id is not None:
            sup.append(self.terminology_id.as_xml("terminology_id"))
        if self.code_list is not None:
            for code in self.code_list:
                code_el = ET.Element("code_list")
                code_el.text = code
                sup.append(code_el)

        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "C_CODE_PHRASE"
        return sup
        
    def from_xml(root: ET.Element, **kwargs):
        rm_typ, occur, nod = CObject.extract_xml_elements(root)
        assumed_val = root.find("./assumed_value")
        if assumed_val is not None:
            assumed_val = CodePhrase.from_xml(assumed_val)
        term_id = root.find("./terminology_id")
        if term_id is not None:
            term_id = TerminologyID.from_xml(term_id)
        code_list_els = root.findall("./code_list")
        code_list = None
        if len(code_list_els) > 0:
            code_list = []
            for code_list_el in code_list_els:
                code_list.append(code_list_el.text)
        return CCodePhrase(rm_typ, occur, nod, assumed_val, term_id, code_list, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))
    
    def as_json(self):
        draft = super().as_json()
        if self.assumed_value is not None:
            draft["assumed_value"] = self.assumed_value.as_json()
        if self.terminology_id is not None:
            draft["terminology_id"] = self.terminology_id.as_json()
        if self.code_list is not None:
            draft["code_list"] = self.code_list
        
        draft["_type"] = "C_CODE_PHRASE"
        return draft
    
    def is_equal(self, other: 'CCodePhrase'):
        return (super().is_equal(other) and
                is_equal_value(self.assumed_value, other.assumed_value) and
                is_equal_value(self.terminology_id, other.terminology_id) and 
                is_equal_value(self.code_list, other.code_list))

    def any_allowed(self):
        raise NotImplementedError()
    
    def default_value(self):
        raise NotImplementedError()
    
    def prototype_value(self):
        raise NotImplementedError()

    def standard_equivalent(self) -> CComplexObject:
        attributes = []

        if self.terminology_id is not None:
            attributes.append(
                CSingleAttribute(
                    "terminology_id",
                    MultiplicityInterval(np.int32(1), np.int32(1)),
                    children=[
                        CComplexObject(
                            "TERMINOLOGY_ID",
                            MultiplicityInterval(np.int32(1), np.int32(1)),
                            "",
                            attributes=[
                                CSingleAttribute(
                                    "value",
                                    MultiplicityInterval(np.int32(1), np.int32(1)),
                                    children=[
                                        CPrimitiveObject(
                                            "STRING",
                                            MultiplicityInterval(np.int32(1), np.int32(1)),
                                            "",
                                            item=CString(
                                                list_open=False,
                                                list_var=[self.terminology_id.value],
                                            ),
                                        )
                                    ],
                                )
                            ],
                        )
                    ],
                )
            )


        if self.code_list is not None:
            attributes.append(
                CSingleAttribute(
                    "code_string",
                    MultiplicityInterval(np.int32(1), np.int32(1)),
                    children=[
                        CPrimitiveObject(
                            "STRING",
                            MultiplicityInterval(np.int32(1), np.int32(1)),
                            "",
                            item=CString(
                                list_open=False,
                                list_var=self.code_list,
                            ),
                        )
                    ],
                )
            )

        return CComplexObject(
            self.rm_type_name,
            self.occurrences,
            self.node_id,
            assumed_value=self.assumed_value,
            attributes=attributes,
        )

class CReferenceObject(CObject):
    """Abstract parent type of C_OBJECT subtypes that are defined by reference."""
    pass

class ArchetypeSlot(CReferenceObject):
    """Constraint describing a slot' where another archetype can occur."""

    includes: Optional[list[Assertion]]
    """List of constraints defining other archetypes that could be included at this point."""

    excludes: Optional[list[Assertion]]
    """List of constraints defining other archetypes that cannot be included at this point."""

    def __init__(self,
                rm_type_name: str,
                occurrences: Interval[np.int32],
                node_id: str,
                includes: Optional[list[Assertion]] = None,
                excludes: Optional[list[Assertion]] = None,
                parent: Optional['ArchetypeConstraint'] = None,
                parent_container_attribute_name: Optional[str] = None,
                list_index: Optional[int] = None,
                **kwargs):
        if includes is not None and len(includes) == 0:
            raise ValueError("If provided, includes cannot be an empty list (invariant: includes_valid)")
        self.includes = includes
        if excludes is not None and len(excludes) == 0:
            raise ValueError("If provided, excludes cannot be an empty list (invariant: excludes_valid)")
        self.excludes = excludes
        super().__init__(rm_type_name, occurrences, node_id, parent, parent_container_attribute_name, list_index, **kwargs)

    def is_equal(self, other):
        return (super().is_equal(other) and
                is_equal_value(self.includes, other.includes) and
                is_equal_value(self.excludes, other.excludes))
    
    def as_json(self):
        draft = super().as_json()
        if self.includes is not None:
            draft["includes"] = [assertion.as_json() for assertion in self.includes]
        if self.excludes is not None:
            draft["excludes"] = [assertion.as_json() for assertion in self.excludes]
        draft["_type"] = "ARCHETYPE_SLOT"
        return draft
    
    def as_xml(self, root_tag=None):
        tag = "archetype_slot" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        if self.includes is not None:
            for incl in self.includes:
                sup.append(incl.as_xml("includes"))
        if self.excludes is not None:
            for excl in self.excludes:
                sup.append(excl.as_xml("excludes"))
        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "ARCHETYPE_SLOT"
        return sup
    
    def from_xml(root: ET.Element, **kwargs):
        rm_typ, occur, nod = CObject.extract_xml_elements(root)
        incl_els = root.findall("./includes")
        incls = None
        if len(incl_els) > 0:
            incls = []
            for incl_el in incl_els:
                incls.append(Assertion.from_xml(incl_el))
        excls = None
        excl_els = root.findall("./excludes")
        if len(excl_els) > 0:
            excls = []
            for excl_el in excl_els:
                excls.append(Assertion.from_xml(excl_el))
        
        return ArchetypeSlot(rm_typ, occur, nod, incls, excls, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))

    def _get_c_string_from_standard_slot_assertion(self, ass: Assertion) -> CString:
        # retrieve the regex from an ADL v1.4 assertion (a subset of all assertions)
        c_str = None
        try:
            assert ass.expression.left_operand.item.lower() == "archetype_id/value"
            c_str = ass.expression.right_operand.item
        except Exception:
            pass

        return c_str

    def archetype_id_valid(self, archetype_id: ArchetypeID):
        if self.excludes is not None:
            for ex_ass in self.excludes:
                c_str = self._get_c_string_from_standard_slot_assertion(ex_ass)
                if c_str is not None:
                    if c_str.valid_value(archetype_id.value):
                        # matched an exclude
                        return False
        if self.includes is not None:
            for inc_ass in self.includes:
                c_str = self._get_c_string_from_standard_slot_assertion(inc_ass)
                if c_str is not None:
                    if c_str.valid_value(archetype_id.value):
                        # matched an include
                        return True

        # didn't match anything
        return (self.excludes is None and self.includes is None) 

    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None):
        # first check the archetype ID matches (we can do this even if we can't then verify the archetype content)
        if isinstance(a_value, Locatable):
            arch_deets = a_value.archetype_details
            if arch_deets is None:
                if raise_exceptions:
                    raise ValueError(f"{path}: item cannot fit into ARCHETYPE_SLOT as its archetype_details were empty")
                return False
            else:
                if not self.archetype_id_valid(arch_deets.archetype_id):
                    if raise_exceptions:
                        raise ValueError(f"{path}: item with archetype_id \'{arch_deets.archetype_id.value}\' does not match ARCHETYPE_SLOT constraint")
                    return False
        else:
            if raise_exceptions:
                raise ValueError(f"{path}: item cannot fit into ARCHETYPE_SLOT as not sub-type of LOCATABLE")
            return False

        if arch_svc is None:
            warnings.warn(ExternalConstraintNotVerifiedWarning("ARCHETYPE_SLOT cannot be verified as not archetype retrieval service was supplied"))
        elif arch_svc.get_archetype_by_id(a_value.archetype_details.archetype_id) is None:
            warnings.warn(ExternalConstraintNotVerifiedWarning(f"ARCHETYPE_SLOT cannot be verified as the archetype retreival service did not contain the required archetype \'{a_value.archetype_details.archetype_id.value}\'"))
        else:
            arch = arch_svc.get_archetype_by_id(a_value.archetype_details.archetype_id)
            return arch.definition.valid_value(a_value, raise_exceptions=raise_exceptions, path=path + "["+ a_value.archetype_details.archetype_id.value +"]", first_call=True, root=arch.definition, archetype=arch, arch_svc=arch_svc, cons_svc=cons_svc, template=template)

class ArchetypeInternalRef(CReferenceObject):
    """A constraint defined by proxy, using a reference to an object constraint 
    defined elsewhere in the same archetype.

    Note that since this object refers to another node, there are two objects 
    with available occurrences values. The local occurrences value on an 
    ARCHETYPE_INTERNAL_REF should always be used; when setting this from a 
    serialised form, if no occurrences is mentioned, the target occurrences 
    should be used (not the standard default of {1..1}); otherwise the locally 
    specified occurrences should be used as normal. When serialising out, 
    if the occurrences is the same as that of the target, it can be left out."""

    target_path: str
    """Reference to an object node using archetype path notation."""

    def __init__(self,
                rm_type_name: str,
                occurrences: Interval[np.int32],
                node_id: str,
                target_path: str,
                parent: Optional[ArchetypeConstraint] = None,
                parent_container_attribute_name: Optional[str] = None,
                list_index: Optional[int] = None,
                **kwargs):
        if target_path == "":
            raise ValueError("target_path cannot be empty (invariant: target_path_valid)")
        self.target_path = target_path
        super().__init__(rm_type_name, occurrences, node_id, parent, parent_container_attribute_name, list_index, **kwargs)

    def is_equal(self, other):
        return (super().is_equal(other) and
                self.target_path == other.target_path)
    
    def as_json(self):
        draft = super().as_json()
        draft["target_path"] = self.target_path
        draft["_type"] = "ARCHETYPE_INTERNAL_REF"
        return draft
    
    def as_xml(self, root_tag=None):
        tag = "archetype_internal_ref" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        tgt = ET.Element("target_path")
        tgt.text = self.target_path
        sup.append(tgt)
        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "ARCHETYPE_INTERNAL_REF"
        return sup
    
    def from_xml(root: ET.Element, **kwargs) -> 'ArchetypeInternalRef':
        rm_typ, occ, nod = CObject.extract_xml_elements(root)
        tgt = root.findtext("./target_path")
        return ArchetypeInternalRef(rm_typ, occ, nod, tgt, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))

    def _path_eval(self, path, check_only, root: ArchetypeConstraint):
        if path.is_self_path():
            return root.constraint_at_path(self.target_path)

        return root.constraint_at_path(self.target_path)._path_eval(path, check_only, root)

    def unfilled_json(self, include_optional_elements=True, root=None):
        return root.constraint_at_path(self.target_path).unfilled_json(include_optional_elements, root)

    
class ConstraintRef(CReferenceObject):
    """Reference to a constraint described in the same archetype, but outside the 
    main constraint structure. This is used to refer to constraints expressed in 
    terms of external resources, such as constraints on terminology value sets."""

    reference: str
    """Reference to a constraint in the archetype local ontology."""

    def __init__(self,
            rm_type_name: str,
            occurrences: Interval[np.int32],
            node_id: str,
            reference: str,
            parent: Optional[ArchetypeConstraint] = None,
            parent_container_attribute_name: Optional[str] = None,
            list_index: Optional[int] = None,
            **kwargs):
        self.reference = reference
        super().__init__(rm_type_name, occurrences, node_id, parent, parent_container_attribute_name, list_index, **kwargs)

    def is_equal(self, other):
        return (super().is_equal(other) and
                self.reference == other.reference)
    
    def as_json(self):
        draft = super().as_json()
        draft["reference"] = self.reference
        draft["_type"] = "CONSTRAINT_REF"
        return draft
    
    def as_xml(self, root_tag=None):
        tag = "constraint_ref" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        tgt = ET.Element("reference")
        tgt.text = self.reference
        sup.append(tgt)
        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "CONSTRAINT_REF"
        return sup
    
    def from_xml(root: ET.Element, **kwargs) -> 'ArchetypeInternalRef':
        rm_typ, occ, nod = CObject.extract_xml_elements(root)
        ref = root.findtext("./reference")
        return ConstraintRef(rm_typ, occ, nod, ref, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))

    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None):
        if cons_svc is None:
            warnings.warn(ExternalConstraintNotVerifiedWarning("CONSTRAINT_REF cannot be verified as constraint resolver not provided."))
            return True

        if archetype is None:
            warnings.warn(ExternalConstraintNotVerifiedWarning("CONSTRAINT_REF cannot be verified as the archetype (containing constraint bindings) was not provided."))
            return True

        term_id, con_bind = archetype.ontology.constraint_binding_and_terminology(self.reference)

        if term_id is None:
            if raise_exceptions:
                raise ValueError(f"{path}: Referenced constraint code {self.reference} does not exist in the archetype")
            return False

        try:
            valid = cons_svc.valid_value(con_bind.value, a_value)
            if valid == False:
                if raise_exceptions:
                    raise ValueError(f"{path}: value of {str(a_value)} does not fulfil constraint {self.reference}")
                return False
        except ConcreteTypeUnsupportedError as ex:
            warnings.warn(ExternalConstraintNotVerifiedWarning(f"Could not verify CONSTRAINT_REF as the concrete type \'{self.rm_type_name}\' was not supported by the provided constraint resolver"))

        return True

class CArchetypeRoot(CComplexObject):
    """C_ARCHETYPE_ROOT as defined in Template.xsd"""
    
    archetype_id: ArchetypeID

    template_id: Optional[TemplateID]

    term_definitions: Optional[list[ArchetypeTerm]]

    term_bindings: Optional[list[TermBindingSet]]

    def __init__(self,
        rm_type_name: str,
        occurrences: Interval[np.int32],
        node_id: str,
        archetype_id: ArchetypeID,
        template_id: Optional[TemplateID] = None,
        term_definitions: Optional[list[ArchetypeTerm]] = None,
        term_bindings: Optional[list[TermBindingSet]] = None,
        assumed_value: Optional[AnyClass] = None,
        attributes: Optional[list[CAttribute]] = None,
        parent: Optional[ArchetypeConstraint] = None,
        parent_container_attribute_name: Optional[str] = None,
        list_index: Optional[int] = None,
        **kwargs):
        self.archetype_id = archetype_id
        self.template_id = template_id
        self.term_definitions = term_definitions
        self.term_bindings = term_bindings
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, attributes, parent, parent_container_attribute_name, list_index, **kwargs)

    def from_xml(root: ET.Element, **kwargs):
        cco : CComplexObject = CComplexObject.from_xml(root, **kwargs)
        aid = ArchetypeID.from_xml(root.find("./archetype_id"))
        tid = root.find("./template_id")
        if tid is not None:
            tid = TemplateID.from_xml(tid)

        tds = root.findall("./term_definitions")
        term_defs = None
        if len(tds) > 0:
            term_defs = []
            for td_el in tds:
                term_defs.append(ArchetypeTerm.from_xml(td_el))

        tbs = root.findall("./term_bindings")
        term_binds = None
        if len(tbs) > 0:
            term_binds = [TermBindingSet.from_xml(tb_el) for tb_el in tbs]
        
        return CArchetypeRoot(cco.rm_type_name, cco.occurrences, cco.node_id, aid, tid, term_defs, term_binds, cco.assumed_value, cco.attributes, cco._parent, cco._parent_container_attribute_name, cco._list_index)
    
    def as_xml(self, root_tag=None):
        tag = "c_archetype_root" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        sup.append(self.archetype_id.as_xml("archetype_id"))
        if self.template_id is not None:
            sup.append(self.template_id.as_xml("template_id"))

        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "C_ARCHETYPE_ROOT"
        
        if self.term_definitions is not None:
            for term_def in self.term_definitions:
                sup.append(term_def.as_xml("term_definitions"))

        if self.term_bindings is not None:
            for term_bind in self.term_bindings:
                sup.append(term_bind.as_xml("term_bindings"))

        return sup
    
    def as_json(self):
        draft = super().as_json()
        draft["archetype_id"] = self.archetype_id.as_json()
        if self.template_id is not None:
            draft["template_id"] = self.template_id.as_json()
        
        if self.term_bindings is not None:
            draft["term_bindings"] = [tb.as_json() for tb in self.term_bindings]

        if self.term_definitions is not None:
            draft["term_definitions"] = [td.as_json() for td in self.term_definitions]

        draft.pop("_type", None) # from the parent class, re-added last below
        draft["_type"] = "C_ARCHETYPE_ROOT"
        return draft
        
    def is_equal(self, other):
        return (super().is_equal(other) and
                is_equal_value(self.archetype_id, other.archetype_id) and
                is_equal_value(self.template_id, other.template_id) and
                is_equal_value(self.term_definitions, other.term_definitions) and
                is_equal_value(self.term_bindings, other.term_bindings))

    def _create_archetype(self, template):
        from pyehr.core.am.aom14.archetype import Archetype
        from pyehr.core.am.opt14 import OperationalTemplate
        template : OperationalTemplate = template
        return Archetype(
            original_language=TerminologyCode(
                template.language.terminology_id.value,
                template.language.code_string
            ),
            definition=self,
            ontology=ArchetypeOntology(
                term_definitions=[
                    CodeDefinitionSet(
                        template.language.code_string,
                        items=self.term_definitions
                    )
                ],
                term_bindings=self.term_bindings
            ),
            archetype_id=self.archetype_id,
            concept=self.node_id
        )

    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None):
        if template is None:
            if raise_exceptions:
                raise ValueError(f"{path}: C_ARCHETYPE_ROOT used outside of a template so cannot parse")
            return False
        arch = self._create_archetype(template)
        return super().valid_value(a_value, raise_exceptions, path, first_call, self, arch, arch_svc, cons_svc, template)

    def unfilled_json(self, include_optional_elements=True, root=None):
        d = super().unfilled_json(include_optional_elements, root=self)
        arch_dets = Archetyped(self.archetype_id, "1.1.0", self.template_id)
        del d["_type"]
        d["archetype_details"] = arch_dets.as_json()
        d["_type"] = self.rm_type_name
        return d
    
# C_DOMAIN_TYPEs that are defined in OpenehrProfile.xsd. Would be in a separate class
#  however they are here to avoid headache of circular import errors

class CDomainPlaceholder(CDomainType):
    """Generic C_DOMAIN_TYPE used as placeholder for unsupported classes.
    assumed_value will always be set to None but may not be in practice"""

    def __init__(self,
            rm_type_name: str,
            occurrences: Interval[np.int32],
            node_id: str,
            assumed_value: Optional[AnyClass] = None,
            parent: Optional['ArchetypeConstraint'] = None,
            parent_container_attribute_name: Optional[str] = None,
            list_index: Optional[int] = None,
            **kwargs):
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, parent, parent_container_attribute_name, list_index, **kwargs)

    def as_json(self):
        warnings.warn("C_DOMAIN_PLACEHOLDER as_xml() used, produced json will be missing elements")
        draft = super().as_json()
        draft["_type"] = "C_DOMAIN_PLACEHOLDER"
        return draft
    
    def as_xml(self, root_tag=None):
        warnings.warn("C_DOMAIN_PLACEHOLDER as_xml() used, produced xml will be missing elements")
        return super().as_xml(root_tag)
    
    def from_xml(root, **kwargs):
        warnings.warn("C_DOMAIN_PLACEHOLDER from_xml() used, produced class structure will not match imported XML")
        rm_typ, occ, nod = CObject.extract_xml_elements(root)
        return CDomainPlaceholder(rm_typ, occ, nod, assumed_value=None, parent=kwargs.get("parent"), parent_container_attribute_name=kwargs.get("parent_container_attribute_name"), list_index=kwargs.get("list_index"))

    def is_equal(self, other):
        return super().is_equal(other)
    
    def any_allowed(self):
        raise NotImplementedError()
    
    def default_value(self):
        raise NotImplementedError()
    
    def prototype_value(self):
        raise NotImplementedError()
    
    def standard_equivalent(self):
        raise NotImplementedError()
    
    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None) :
        raise NotImplementedError()

class CQuantityItem(AnyClass, IXMLSupport):
    """C_QUANTITY_ITEM as defined in OpenehrProfile.xsd"""
    
    magnitude : Optional[Interval[np.float32]]

    precision: Optional[Interval[np.int32]]

    units: str

    def __init__(self, units: str, magnitude: Optional[Interval[np.float32]] = None, precision: Optional[Interval[np.int32]] = None, **kwargs):
        self.units = units
        self.magnitude = magnitude
        self.precision = precision

    def is_equal(self, other: 'CQuantityItem'):
        return (type(self) == type(other) and
                is_equal_value(self.magnitude, other.magnitude) and
                is_equal_value(self.precision, other.precision))
    
    def as_json(self):
        draft = {
            "units": self.units
        }
        if self.magnitude is not None:
            draft["magnitude"] = self.magnitude.as_json()
        if self.precision is not None:
            draft["precision"] = self.precision.as_json()
        draft["_type"] = "C_QUANTITY_ITEM"
        return draft
    
    def as_xml(self, root_tag = None):
        tag = "c_quantity_item" if root_tag is None else root_tag
        root = ET.Element(tag)

        if self.magnitude is not None:
            root.append(self.magnitude.as_xml("magnitude"))
        
        if self.precision is not None:
            root.append(self.precision.as_xml("precision"))

        unit_el = ET.Element("units")
        unit_el.text = self.units
        root.append(unit_el)

        return root
    
    @staticmethod
    def from_xml(root, **kwargs):
        units = root.findtext("./units")

        mag_el = root.find("./magnitude")
        mag = Interval.from_xml(mag_el, np.float32) if mag_el is not None else None

        prec_el = root.find("./precision")
        prec = Interval.from_xml(prec_el, np.int32) if prec_el is not None else None

        return CQuantityItem(units, mag, prec)

class CDVQuantity(CDomainType):
    """C_DV_QUANTITY as defined in OpenehrProfile.xsd"""
    
    property_var : Optional[CodePhrase]

    list_var : Optional[list[CQuantityItem]]

    assumed_value: Optional[DVQuantity]

    def __init__(self,
            rm_type_name: str,
            occurrences: Interval[np.int32],
            node_id: str,
            assumed_value: Optional[DVQuantity] = None,
            property_var: Optional[CodePhrase] = None,
            list_var: Optional[list[CQuantityItem]] = None,
            parent: Optional['ArchetypeConstraint'] = None,
            parent_container_attribute_name: Optional[str] = None,
            list_index: Optional[int] = None,
            **kwargs):
        self.property_var = property_var
        self.list_var = list_var
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, parent, parent_container_attribute_name, list_index, **kwargs)

    def as_xml(self, root_tag=None):
        tag = "cdvquantity" if root_tag is None else root_tag
        sup = super().as_xml(tag)
        if self.property_var is not None:
            sup.append(self.property_var.as_xml("property"))
        if self.list_var is not None:
            for quant_item in self.list_var:
                sup.append(quant_item.as_xml("list"))

        sup.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        sup.attrib["xsi:type"] = "C_DV_QUANTITY"
        return sup

    def from_xml(root: ET.Element, **kwargs):
        rm_typ, occ, nod = CObject.extract_xml_elements(root)
        
        assval_el = root.find("./assumed_value")
        assumed_value = DVQuantity.from_xml(assval_el) if assval_el is not None else None

        prop_el = root.find("./property")
        property_val = CodePhrase.from_xml(prop_el) if prop_el is not None else None

        list_els = root.findall("./list")
        list_val = None
        if len(list_els) > 0:
            list_val = []
            for list_el in list_els:
                list_val.append(CQuantityItem.from_xml(list_el))
        
        return CDVQuantity(rm_typ, occ, nod, assumed_value, property_val, list_val)
    
    def as_json(self):
        draft = super().as_json()
        if self.property_var is not None:
            draft["property"] = self.property_var.as_json()
        if self.list_var is not None:
            draft["list"] = [lst.as_json() for lst in self.list_var]
        draft["_type"] = "C_DV_QUANTITY"
        return draft
    
    def is_equal(self, other):
        return (super().is_equal(other) and
                is_equal_value(self.property_var, other.property_var) and
                is_equal_value(self.list_var, other.list_var))
    
    def any_allowed(self):
        raise NotImplementedError()
    
    def default_value(self):
        raise NotImplementedError()
    
    def prototype_value(self):
        raise NotImplementedError()
    
    def standard_equivalent(self):
        attributes = []

        def encompassing_interval(intervals):
            lower = min((interval.lower for interval in intervals if interval.lower is not None), default=None)
            upper = max((interval.upper for interval in intervals if interval.upper is not None), default=None)
            lower_included = any(
                interval.lower == lower and interval.lower_included
                for interval in intervals
                if interval.lower is not None
            )
            upper_included = any(
                interval.upper == upper and interval.upper_included
                for interval in intervals
                if interval.upper is not None
            )

            for interval in intervals:
                if (
                    interval.lower == lower
                    and interval.upper == upper
                    and interval.lower_included == lower_included
                    and interval.upper_included == upper_included
                ):
                    return interval

            return ProperInterval(lower, upper, lower_included, upper_included)

        if self.list_var is not None:
            magnitudes = [item.magnitude for item in self.list_var if item.magnitude is not None]
            units = [item.units for item in self.list_var]
            precisions = [item.precision for item in self.list_var if item.precision is not None]

            if magnitudes:
                attributes.append(
                    CSingleAttribute(
                        "magnitude",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        children=[
                            CPrimitiveObject(
                                "REAL",
                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                "",
                                CReal(range=encompassing_interval(magnitudes)),
                            )
                        ],
                    )
                )

            attributes.append(
                CSingleAttribute(
                    "units",
                    MultiplicityInterval(np.int32(1), np.int32(1)),
                    children=[
                        CPrimitiveObject(
                            "STRING",
                            MultiplicityInterval(np.int32(1), np.int32(1)),
                            "",
                            CString(list_open=False, list_var=units),
                        )
                    ],
                )
            )

            if precisions:
                attributes.append(
                    CSingleAttribute(
                        "precision",
                        MultiplicityInterval(np.int32(0), np.int32(1)),
                        children=[
                            CPrimitiveObject(
                                "INTEGER",
                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                "",
                                CReal(range=encompassing_interval(precisions)),
                            )
                        ],
                    )
                )

        return CComplexObject(
            self.rm_type_name,
            self.occurrences,
            self.node_id,
            assumed_value=self.assumed_value,
            attributes=attributes,
        )

class CDVOrdinal(CDomainType):
    """C_DV_ORDINAL as defined in OpenehrProfile.xsd"""

    list_var: Optional[list[DVOrdinal]]

    assumed_value: Optional[DVOrdinal]

    def __init__(self,
            rm_type_name: str,
            occurrences: Interval[np.int32],
            node_id: str,
            list_var: Optional[list[DVOrdinal]] = None,
            assumed_value: Optional[DVOrdinal] = None,
            parent: Optional['ArchetypeConstraint'] = None,
            parent_container_attribute_name: Optional[str] = None,
            list_index: Optional[int] = None,
            **kwargs):
        self.list_var = list_var
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, parent, parent_container_attribute_name, list_index, **kwargs)

    def as_xml(self, root_tag=None):
        draft = super().as_xml("c_dv_ordinal" if root_tag is None else root_tag)
        if self.list_var is not None:
            for item in self.list_var:
                draft.append(item.as_xml("list"))
        draft.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        draft.attrib["xsi:type"] = "C_DV_ORDINAL"
        return draft
    
    def as_json(self):
        draft = super().as_json()
        if self.list_var is not None:
            draft["list"] = [item.as_json() for item in self.list_var]
        draft["_type"] = "C_DV_ORDINAL"
        return draft
    
    @staticmethod
    def from_xml(root, **kwargs):
        rm_typ, occ, nod = CObject.extract_xml_elements(root)

        assval_el = root.find("./assumed_value")
        assumed_value = DVOrdinal.from_xml(assval_el) if assval_el is not None else None

        list_els = root.findall("./list")
        list_val = None
        if len(list_els) > 0:
            list_val = []
            for list_el in list_els:
                list_val.append(DVOrdinal.from_xml(list_el))

        return CDVOrdinal(rm_typ, occ, nod, list_val, assumed_value)
    
    def is_equal(self, other: 'CDVOrdinal'):
        return (super().is_equal(other) and
                is_equal_value(self.list_var, other.list_var))
    
    def any_allowed(self):
        raise NotImplementedError()
    
    def default_value(self):
        raise NotImplementedError()
    
    def prototype_value(self):
        raise NotImplementedError()
    
    def standard_equivalent(self):
        def ordinal_constraint(item: DVOrdinal) -> CComplexObject:
            constraint = CComplexObject(
                "DV_ORDINAL",
                MultiplicityInterval(np.int32(1), np.int32(1)),
                "",
                attributes=[
                    CSingleAttribute(
                        "value",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        children=[
                            CPrimitiveObject(
                                "INTEGER",
                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                "",
                                CInteger([int(item.value)])
                            )
                        ]
                    ),
                    CSingleAttribute(
                        "symbol",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        children=[
                            CComplexObject(
                                "DV_CODED_TEXT",
                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                "",
                                attributes=[
                                    CSingleAttribute(
                                        "value",
                                        MultiplicityInterval(np.int32(1), np.int32(1)),
                                        children=[
                                            CPrimitiveObject(
                                                "STRING",
                                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                                "",
                                                CString(list_open=False, list_var=[item.symbol.value])
                                            )
                                        ]
                                    ),
                                    CSingleAttribute(
                                        "defining_code",
                                        MultiplicityInterval(np.int32(1), np.int32(1)),
                                        children=[
                                            CComplexObject(
                                                "CODE_PHRASE",
                                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                                "",
                                                attributes=[
                                                    CSingleAttribute(
                                                        "terminology_id",
                                                        MultiplicityInterval(np.int32(1), np.int32(1)),
                                                        children=[
                                                            CComplexObject(
                                                                "TERMINOLOGY_ID",
                                                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                                                "",
                                                                attributes=[
                                                                    CSingleAttribute(
                                                                        "value",
                                                                        MultiplicityInterval(np.int32(1), np.int32(1)),
                                                                        children=[
                                                                            CPrimitiveObject(
                                                                                "STRING",
                                                                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                                                                "",
                                                                                CString(list_open=False, list_var=[item.symbol.defining_code.terminology_id.value])
                                                                            )
                                                                        ]
                                                                    )
                                                                ]
                                                            )
                                                        ]
                                                    ),
                                                    CSingleAttribute(
                                                        "code_string",
                                                        MultiplicityInterval(np.int32(1), np.int32(1)),
                                                        children=[
                                                            CPrimitiveObject(
                                                                "STRING",
                                                                MultiplicityInterval(np.int32(1), np.int32(1)),
                                                                "",
                                                                CString(list_open=False, list_var=[item.symbol.defining_code.code_string])
                                                            )
                                                        ]
                                                    )
                                                ]
                                            )
                                        ]
                                    )
                                ]
                            )
                        ]
                    )
                ]
            )

            return constraint

        if self.list_var is None:
            return CComplexObject(self.rm_type_name, self.occurrences, self.node_id)

        values = [item.value for item in self.list_var]
        symbols = [item.symbol.value for item in self.list_var]
        terminology_ids = [item.symbol.defining_code.terminology_id.value for item in self.list_var]
        codes = [item.symbol.defining_code.code_string for item in self.list_var]

        symbol = CComplexObject(
            "DV_CODED_TEXT",
            MultiplicityInterval(np.int32(1), np.int32(1)),
            "",
            attributes=[
                CSingleAttribute(
                    "value",
                    MultiplicityInterval(np.int32(1), np.int32(1)),
                    children=[
                        CPrimitiveObject(
                            "STRING",
                            MultiplicityInterval(np.int32(1), np.int32(1)),
                            "",
                            CString(list_open=False, list_var=symbols)
                        )
                    ]
                ),
                CSingleAttribute(
                    "defining_code",
                    MultiplicityInterval(np.int32(1), np.int32(1)),
                    children=[
                        CComplexObject(
                            "CODE_PHRASE",
                            MultiplicityInterval(np.int32(1), np.int32(1)),
                            "",
                            attributes=[
                                CSingleAttribute(
                                    "terminology_id",
                                    MultiplicityInterval(np.int32(1), np.int32(1)),
                                    children=[
                                        CComplexObject(
                                            "TERMINOLOGY_ID",
                                            MultiplicityInterval(np.int32(1), np.int32(1)),
                                            "",
                                            attributes=[
                                                CSingleAttribute(
                                                    "value",
                                                    MultiplicityInterval(np.int32(1), np.int32(1)),
                                                    children=[
                                                        CPrimitiveObject(
                                                            "STRING",
                                                            MultiplicityInterval(np.int32(1), np.int32(1)),
                                                            "",
                                                            CString(list_open=False, list_var=terminology_ids)
                                                        )
                                                    ]
                                                )
                                            ]
                                        )
                                    ]
                                ),
                                CSingleAttribute(
                                    "code_string",
                                    MultiplicityInterval(np.int32(1), np.int32(1)),
                                    children=[
                                        CPrimitiveObject(
                                            "STRING",
                                            MultiplicityInterval(np.int32(1), np.int32(1)),
                                            "",
                                            CString(list_open=False, list_var=codes)
                                        )
                                    ]
                                )
                            ]
                        )
                    ]
                )
            ]
        )

        attributes = [
            CSingleAttribute(
                "value",
                MultiplicityInterval(np.int32(1), np.int32(1)),
                children=[
                    CPrimitiveObject(
                        "INTEGER",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        "",
                        CInteger(list_var=values)
                    )
                ]
            ),
            CSingleAttribute(
                "symbol",
                MultiplicityInterval(np.int32(1), np.int32(1)),
                children=[symbol]
            )
        ]

        statuses = [item.normal_status for item in self.list_var if item.normal_status is not None]
        if statuses:
            attributes.append(
                CSingleAttribute(
                    "normal_status",
                    MultiplicityInterval(np.int32(0), np.int32(1)),
                    children=[
                        CCodePhrase(
                            "CODE_PHRASE",
                            MultiplicityInterval(np.int32(1), np.int32(1)),
                            "",
                            terminology_id=TerminologyID(statuses[0].terminology_id.value),
                            code_list=[status.code_string for status in statuses]
                        ).standard_equivalent()
                    ]
                )
            )

        normal_ranges = []
        for item in self.list_var:
            if item.normal_range is not None:
                normal_ranges.append(item.normal_range)

        normal_range_lower_min = "WAIT"
        normal_range_lower_min_lower_included = False
        normal_range_upper_max = "WAIT"
        normal_range_upper_max_upper_included = False

        for dvinterval in normal_ranges:
            interval = dvinterval.value
            if normal_range_lower_min == "WAIT":
                normal_range_lower_min = interval.lower
                normal_range_lower_min_lower_included = interval.lower_included

            if normal_range_upper_max == "WAIT":
                normal_range_upper_max = interval.upper
                normal_range_upper_max_upper_included = interval.upper_included

            if normal_range_lower_min is not None and (interval.lower is not None and interval.lower.value < normal_range_lower_min.value):
                normal_range_lower_min = interval.lower
                normal_range_lower_min_lower_included = interval.lower_included

            if normal_range_upper_max is not None and (interval.upper is not None and interval.upper.value > normal_range_upper_max.value):
                normal_range_upper_max = interval.upper
                normal_range_upper_max_upper_included = interval.upper_included        

        if len(normal_ranges) > 0:
            interval_attributes = []
            if normal_range_lower_min is not None:
                interval_attributes.append(
                    CSingleAttribute(
                        "lower",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        children=[ordinal_constraint(normal_range_lower_min)]
                    )
                )
            if normal_range_upper_max is not None:
                interval_attributes.append(
                    CSingleAttribute(
                        "upper",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        children=[ordinal_constraint(normal_range_upper_max)]
                    )
                )
            interval_attributes.extend([
                CSingleAttribute(
                    "lower_included",
                    MultiplicityInterval(np.int32(1), np.int32(1)),
                    children=[CPrimitiveObject(
                        "BOOLEAN",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        "",
                        CBoolean(normal_range_lower_min_lower_included, not normal_range_lower_min_lower_included)
                    )]
                ),
                CSingleAttribute(
                    "upper_included",
                    MultiplicityInterval(np.int32(1), np.int32(1)),
                    children=[CPrimitiveObject(
                        "BOOLEAN",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        "",
                        CBoolean(normal_range_upper_max_upper_included, not normal_range_upper_max_upper_included)
                    )]
                )
            ])
            attributes.append(
                CSingleAttribute(
                    "normal_range",
                    MultiplicityInterval(np.int32(0), np.int32(1)),
                    children=[CComplexObject(
                        "DV_INTERVAL",
                        MultiplicityInterval(np.int32(1), np.int32(1)),
                        "",
                        attributes=interval_attributes
                    )]
                )
            )

        return CComplexObject(
            self.rm_type_name,
            self.occurrences,
            self.node_id,
            assumed_value=self.assumed_value,
            attributes=attributes
        )
    

class AMState(AnyClass, IXMLSupport):
    """(Abstract) STATE as defined in OpenehrProfile.xsd"""

    name: str

    @abstractmethod
    def __init__(self, name: str, **kwargs):
        self.name = name
        super().__init__()

    @abstractmethod
    def is_equal(self, other: 'AMState'):
        return (type(self) == type(other) and
                is_equal_value(self.name, other.name))
    
    @abstractmethod
    def as_json(self):
        return {
            "name": self.name
        }
    
    @abstractmethod
    def as_xml(self, root_tag = None):
        root = ET.Element("state" if root_tag is None else root_tag)
        name_el = ET.Element("name")
        name_el.text = self.name
        root.append(name_el)
        return root
    
    def extract_xml_elements(root: ET.Element) -> str:
        """Extracts `name` from the state subclass"""
        return root.findtext("./name")
    
    @abstractmethod
    def from_xml(root: ET.Element, **kwargs):
        # type can be inferred from whether or not 'transitions' is present
        if len(root.findall("./transitions")) > 0:
            return AMNonTerminalState.from_xml(root)
        else:
            return AMTerminalState.from_xml(root)
    
class AMTransition(AnyClass, IXMLSupport):
    """TRANSITION as defined in OpenehrProfile.xsd"""

    event: str

    action: Optional[str]

    guard: Optional[str]

    next_state: Optional[AMState]

    def __init__(self, event: str, action: Optional[str] = None, guard: Optional[str] = None, next_state: Optional[AMState] = None):
        self.event = event
        self.action = action
        self.guard = guard
        self.next_state = next_state
        super().__init__()

    def is_equal(self, other: 'AMTransition'):
        return (type(self) == type(other) and
                is_equal_value(self.event, other.event) and
                is_equal_value(self.guard, other.guard) and
                is_equal_value(self.next_state, other.next_state))
    
    def as_json(self):
        draft = {
            "event": self.event
        }
        if self.action is not None:
            draft["action"] = self.action
        if self.guard is not None:
            draft["guard"] = self.guard
        if self.next_state is not None:
            draft["next_state"] = self.next_state.as_json()
        draft["_type"] = "TRANSITION"

    def as_xml(self, root_tag = None):
        root = ET.Element("transition" if root_tag is None else root_tag)
        event_el = ET.Element("event")
        event_el.text = self.event
        root.append(event_el)
        if self.action is not None:
            act_el = ET.Element("action")
            act_el.text = self.action
            root.append(act_el)
        if self.guard is not None:
            gua_el = ET.Element("guard")
            gua_el.text = self.guard
            root.append(gua_el)
        if self.next_state is not None:
            root.append(self.next_state.as_xml("next_state"))
        return root
    
    @staticmethod
    def from_xml(root: ET.Element, **kwargs):
        ev = root.findtext("./event")
        act = root.findtext("./action")
        gua = root.findtext("./guard")
        next_el = root.find("./next_state")
        next = None
        if next_el is not None:
            next = AMState.from_xml(next_el)
        return AMTransition(ev, act, gua, next)

class AMNonTerminalState(AMState):
    """NON_TERMINAL_STATE as defined in OpenehrProfile.xsd"""

    transitions: list[AMTransition]

    def __init__(self, name: str, transitions: list[AMTransition]):
        self.transitions = transitions
        super().__init__(name)

    def is_equal(self, other: 'AMNonTerminalState'):
        return (super().is_equal(other) and
                is_equal_value(self.transitions, other.transitions))
    
    def as_json(self):
        draft = super().as_json()
        draft["transitions"] = [transition.as_json() for transition in self.transitions]
        draft["_type"] = "NON_TERMINAL_STATE"
        return draft
    
    def as_xml(self, root_tag=None):
        root = super().as_xml("non_terminal_state" if root_tag is None else root_tag)
        for transition in self.transitions:
            root.append(transition.as_xml("transitions"))
        root.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        root.attrib["xsi:type"] = "NON_TERMINAL_STATE"
        return root

    @staticmethod
    def from_xml(root, **kwargs):
        name = AMState.extract_xml_elements(root)
        trans_els = root.findall("./transitions")
        trans = []
        for trans_el in trans_els:
            trans.append(AMTransition.from_xml(trans_el))
        return AMNonTerminalState(name, trans)

class AMTerminalState(AMState):
    """TERMINAL_STATE as defined in OpenehrProfile.xsd"""

    def __init__(self, name, **kwargs):
        super().__init__(name, **kwargs)

    def is_equal(self, other):
        return super().is_equal(other)
    
    def as_json(self):
        draft = super().as_json()
        draft["_type"] = "TERMINAL_STATE"
        return draft
    
    def as_xml(self, root_tag=None):
        draft = super().as_xml("terminal_state" if root_tag is None else root_tag)

        draft.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        draft.attrib["xsi:type"] = "TERMINAL_STATE"
        return draft
    
    def from_xml(root: ET.Element, **kwargs):
        name = AMState.extract_xml_elements(root)
        return AMTerminalState(name)
    
class AMStateMachine(AnyClass, IXMLSupport):
    """STATE_MACHINE as defined in OpenehrProfile.xsd"""

    states: list[AMState]

    def __init__(self, states: list[AMState], **kwargs):
        self.states = states
        super().__init__(**kwargs)

    def is_equal(self, other):
        return (type(self) == type(other) and
                is_equal_value(self.states, other.states))

    def as_json(self):
        return {
            "states": [state.as_json() for state in self.states],
            "_type": "STATE_MACHINE"
        }
    
    def as_xml(self, root_tag = None):
        root = ET.Element("state_machine" if root_tag is None else root_tag)
        for state in self.states:
            root.append(state.as_xml("states"))
        return root
    
    def from_xml(root: ET.Element, **kwargs):
        states_els = root.findall("./states")
        states = []
        for state_el in states_els:
            states.append(AMState.from_xml(state_el))
        return AMStateMachine(states)
    
class CDVState(CDomainType):
    """C_DV_STATE as defined in OpenehrProfile.xsd"""

    value: AMStateMachine

    def __init__(self,
        rm_type_name: str,
        occurrences: Interval[np.int32],
        node_id: str,
        value: AMStateMachine,
        assumed_value: Optional[DVState] = None,
        parent: Optional['ArchetypeConstraint'] = None,
        parent_container_attribute_name: Optional[str] = None,
        list_index: Optional[int] = None,
        **kwargs):
        self.value = value
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, parent, parent_container_attribute_name, list_index, **kwargs)

    def is_equal(self, other):
        return (super().is_equal(other) and
                self.value.is_equal(other.value))
    
    def as_json(self):
        draft = super().as_json()
        draft["value"] = self.value.as_json()
        draft["_type"] = "C_DV_STATE"

    def as_xml(self, root_tag=None):
        draft = super().as_xml(root_tag)
        draft.append(self.value.as_xml("value"))
        draft.attrib["xmlns:xsi"] = "http://www.w3.org/2001/XMLSchema-instance"
        draft.attrib["xsi:type"] = "C_DV_STATE"
        return draft
    
    def from_xml(root: ET.Element, **kwargs):
        rm_typ, occ, nod = CObject.extract_xml_elements(root)

        assval_el = root.find("./assumed_value")
        assumed_value = DVState.from_xml(assval_el) if assval_el is not None else None

        value = AMStateMachine.from_xml(root.find("./value"))

        return CDVState(rm_typ, occ, nod, value, assumed_value)
    
    def any_allowed(self):
        raise NotImplementedError()
    
    def default_value(self):
        raise NotImplementedError()
    
    def prototype_value(self):
        raise NotImplementedError()
    
    def standard_equivalent(self):
        raise NotImplementedError()
    
    def valid_value(self, a_value: AnyClass, raise_exceptions: bool = False, path: str = "", first_call=True, root=None, archetype=None, arch_svc :Optional[IArchetypeRetriever] = None, cons_svc: Optional[IConstraintResolver] = None, template = None):
        raise NotImplementedError()

class CCodeReference(CCodePhrase):
    """C_CODE_REFERENCE as defined in Template.xsd"""

    reference_set_uri : Uri 

    def __init__(self,
        rm_type_name: str,
        occurrences: Interval[np.int32],
        node_id: str,
        reference_set_uri: Uri,
        assumed_value: Optional[CodePhrase] = None,
        terminology_id: Optional[TerminologyID] = None,
        code_list: Optional[list[str]] = None,
        parent: Optional['ArchetypeConstraint'] = None,
        parent_container_attribute_name: Optional[str] = None,
        list_index: Optional[int] = None,
        **kwargs):
        self.reference_set_uri = reference_set_uri
        super().__init__(rm_type_name, occurrences, node_id, assumed_value, terminology_id, code_list, parent, parent_container_attribute_name, list_index, **kwargs)

    def is_equal(self, other):
        return (super().is_equal(other) and
                is_equal_value(self.reference_set_uri, other.reference_set_uri))

    def as_json(self):
        draft = super().as_json()
        draft["reference_set_uri"] = self.reference_set_uri
        draft.pop("_type", None) # from the parent class, re-added last below
        draft["_type"] = "C_CODE_REFERENCE"
        return draft

    def as_xml(self, root_tag=None):
        draft = super().as_xml(root_tag)
        rsu_el = ET.Element("referenceSetUri")
        rsu_el.text = self.reference_set_uri
        draft.append(rsu_el)
        draft.attrib["xsi:type"] = "C_CODE_REFERENCE"
        return draft

    @staticmethod
    def from_xml(root, **kwargs):
        sup = CCodePhrase.from_xml(root, **kwargs)
        rsu = root.findtext("./referenceSetUri")
        return CCodeReference(sup.rm_type_name, sup.occurrences, sup.node_id, rsu, sup.assumed_value, sup.terminology_id, sup.code_list, sup._parent, sup._parent_container_attribute_name, sup._list_index)

    def valid_value(self, a_value, raise_exceptions = False, path = "", first_call=True, root=None, archetype=None, arch_svc = None, cons_svc = None, template=None):
        valid = super().valid_value(a_value, raise_exceptions, path, first_call, root, archetype, arch_svc, cons_svc, template)

        if cons_svc is not None:
            try:
                valid = valid and cons_svc.valid_value(self.reference_set_uri, a_value)
                if valid == False:
                    if raise_exceptions:
                        raise ValueError(f"{path}: value of {str(a_value)} does not fulfil constraint with uri \'{self.reference_set_uri}\'")
            except ConcreteTypeUnsupportedError as ex:
                warnings.warn(ExternalConstraintNotVerifiedWarning(f"Could not verify C_CODE_REFERENCE as the concrete type \'{self.rm_type_name}\' was not supported by the provided constraint resolver"))
        else:
            warnings.warn(ExternalConstraintNotVerifiedWarning(f"Could not verify C_CODE_REFERENCE as a constraint resolver was not provided"))

        return valid

    def unfilled_json(self, include_optional_elements=True, root=None):
        if self.code_list is None and self.terminology_id is None:
            from pyehr.core.am.aom14.archetype.constraint_model.prototypes import OPENEHR_TYPE_TO_PROTOTYPE_MAP
            return OPENEHR_TYPE_TO_PROTOTYPE_MAP["CODE_PHRASE"].unfilled_json(include_optional_elements=False)

def _recurse_resolve_archetype_internal_refs(obj: CObject, root: Optional[CObject] = None) -> CObject:
    if isinstance(obj, CComplexObject):
        if isinstance(obj, CArchetypeRoot):
            root = obj
        if obj.attributes is not None:
            for attribute in obj.attributes:
                if attribute.children is not None:
                    new_children = []
                    for child in attribute.children:
                         new_children.append(_recurse_resolve_archetype_internal_refs(child, root))
                    attribute.children = new_children
        return obj
    elif isinstance(obj, ArchetypeInternalRef):
        new_obj = root.constraint_at_path(obj.target_path)
        if new_obj is None:
            raise ValueError(f"ARCHETYPE_INTERNAL_REF pointing to {obj.target_path} could not be resolved.")
        new_obj = copy(new_obj)
        new_obj.occurrences = obj.occurrences
        return _recurse_resolve_archetype_internal_refs(new_obj, root)
    else:
        return obj

def resolve_archetype_internal_refs(obj: CObject) -> CObject:
    """Takes an object constraint, and returns a deep copy of the same object
    with any internal references resolved to their targets."""
    new_obj = deepcopy(obj)
    return _recurse_resolve_archetype_internal_refs(new_obj, new_obj)

def _remove_optional_attributes(obj: CComplexObject):
    if obj is None:
        return None
    new_obj = copy(obj)
    new_attr_list = []
    if new_obj.attributes is not None:
        for attribute in new_obj.attributes:
            if not attribute.existence.has(0):
                new_attr_list.append(attribute)
    new_obj.attributes = new_attr_list
    return new_obj

def _recurse_add_rm_constraints(obj: CComplexObject):
    from pyehr.core.am.aom14.archetype.constraint_model.prototypes import OPENEHR_TYPE_TO_PROTOTYPE_MAP
    if not isinstance(obj, CComplexObject):
        return obj

    rm_proto = OPENEHR_TYPE_TO_PROTOTYPE_MAP.get(obj.rm_type_name)
    if rm_proto is None:
        return obj
    
    required_rm_proto = _remove_optional_attributes(rm_proto)
    
    if obj.attributes is None:
        obj.attributes = required_rm_proto.attributes
    else:
        d = dict()
        for required_rm_attr in required_rm_proto.attributes:
            d[required_rm_attr.rm_attribute_name] = required_rm_attr
        for existing_attr in obj.attributes:
            if existing_attr.rm_attribute_name in d:
                del d[existing_attr.rm_attribute_name]
        for missing_required_attr in d.values():
            copy_attr = deepcopy(missing_required_attr)
            if copy_attr.children is not None:
                for child in copy_attr.children:
                    child.attributes = None
            obj.attributes.append(copy_attr)


    for attr in obj.attributes:
        if attr.children is not None:
            for child in attr.children:
                child = _recurse_add_rm_constraints(child)

    return obj

def add_rm_constraints(obj: CComplexObject) -> CComplexObject:
    """Takes an object constraint, and returns a deep copy of the same object
    with constraints from RM objects added to the constraint model.

    Skips any class not a descendant of C_COMPLEX_OBJECT.
    
    :param include_optional_elements: (Optional, default=False) If set to True, add all
                                      the optional fields from the RM to the constraint model
                                      of the object"""
    new_obj = deepcopy(obj)
    return _recurse_add_rm_constraints(new_obj)
